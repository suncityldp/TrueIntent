"""Freeze comparable V1 / V2 editor outputs before reading independent labels."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from trueintent.xhs import GoalNote, Note, analyze

SAMPLE = ROOT / "examples/xhs-goals"
MODULE = ROOT / "backend/trueintent"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, rows):
    with path.open("x", encoding="utf8") as output:
        json.dump(rows, output, ensure_ascii=False, indent=2)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def freeze(folder):
    records = load(SAMPLE / "holdout.json")
    folder.mkdir(parents=True, exist_ok=False)
    report = []
    review = []
    order = {}
    for i, row in enumerate(records):
        draft = GoalNote.model_validate(row["note"])
        goal = draft.brief.objective
        legacy = (
            goal
            if goal in {"save", "consult"}
            else "consult"
            if goal in ("buy", "book", "visit")
            else "search"
            if draft.brief.entry == "search"
            else "save"
        )
        old = Note.model_validate(
            {**draft.model_dump(exclude={"pages", "brief"}), "goal": legacy}
        )
        a, b = analyze(old), analyze(draft)
        report.append({"id": row["id"], "legacy": legacy, "before": a, "after": b})
        options = []
        for item in [a, b]:
            d = item.get("decision", {})
            options.append(
                {
                    "first": d.get("first")
                    or next(
                        (f["advice"] for f in item["findings"]),
                        item["drafts"]["outline"],
                    ),
                    "guidance": item["drafts"],
                    "issues": [[f["evidence"], f["advice"]] for f in item["findings"]],
                }
            )
        swap = (
            int(hashlib.sha256((str(row["id"]) + "-order").encode()).hexdigest(), 16)
            % 2
        )
        if swap:
            options.reverse()
        order[row["id"]] = "A" if swap else "B"
        review.append(
            {"id": row["id"], "material": row["note"], "A": options[0], "B": options[1]}
        )
    save(folder / "predictions.json", report)
    save(folder / "editor.json", review)
    save(folder / "order.json", order)
    sources = [
        MODULE / f
        for f in (
            "xhs.py",
            "xhs_editor.py",
            "xhs_goals.py",
            "xhs_goals.json",
            "preflight.py",
        )
    ]
    digests = {
        p.name: sha(p)
        for p in [
            *sources,
            SAMPLE / "holdout.json",
            Path(__file__),
            *folder.glob("*.json"),
        ]
    }
    save(folder / "freeze.json", digests)
    print(len(report), "tasks frozen", digests["predictions.json"])


def check(folder):
    locked = load(folder / "freeze.json")
    for path in [
        folder / "predictions.json",
        folder / "order.json",
        folder / "editor.json",
        SAMPLE / "holdout.json",
        Path(__file__),
    ]:
        if sha(path) != locked[path.name]:
            raise ValueError(f"changed after freeze: {path.name}")
    labels = load(SAMPLE / "labels.json")
    by_id = {row["id"]: row for row in labels}
    pairs = load(folder / "predictions.json")
    if (
        {r["id"] for r in pairs} != set(by_id)
        or len(labels) != len(pairs)
        or len(labels) != len(by_id)
    ):
        raise ValueError("Case IDs must be unique and match the answer key")
    cases = []
    for row in pairs:
        key = by_id[row["id"]]
        d = row["after"]["decision"]
        cases.append(
            {
                "id": row["id"],
                "expected": key["expected"],
                "actual": d["state"],
                "matches": key["expected"] == d["state"],
                "why": key["reason"],
                "advice": d["first"],
            }
        )
    scores = {
        s: {
            "matched": sum(r["matches"] for r in cases if r["expected"] == s),
            "total": n,
        }
        for s, n in Counter(r["expected"] for r in cases).items()
    }
    save(
        folder / "scored.json",
        {
            "labels_sha256": sha(SAMPLE / "labels.json"),
            "scores": scores,
            "cases": cases,
        },
    )
    print(scores)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("freeze", "check"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    (freeze if args.operation == "freeze" else check)(args.folder)

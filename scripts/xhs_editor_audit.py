"""Run a blind review batch without changing the initial frozen evaluation script."""

import argparse
from pathlib import Path

import verify_xhs_goals as review


def summarize(folder: Path):
    saved = review.load(folder / "freeze.json")
    for name in ("predictions.json", "editor.json", "order.json"):
        if review.sha(folder / name) != saved[name]:
            raise ValueError(f"Changed after freezing: {name}")
    ordered = review.load(folder / "order.json")
    scores = review.load(folder / "scored.json")
    if scores["labels_sha256"] != review.sha(review.SAMPLE / "labels.json"):
        raise ValueError("Changed answer key")
    categories = {row["id"]: row["expected"] for row in scores["cases"]}
    judges = []
    files = ["judge-a.json", "judge-b.json"]
    for name in files:
        rows = review.load(folder / name)
        records = {row["id"]: row for row in rows}
        if (
            len(rows) != len(ordered)
            or set(records) != set(ordered)
            or set(categories) != set(ordered)
            or any(type(row[key]) is not bool for row in rows for key in ("A", "B"))
        ):
            raise ValueError(f"Invalid or missing ratings in {name}")
        judges.append(records)
    decoded = {}
    for key, letter in ordered.items():
        result = {}
        for goal, code in (("v2", letter), ("legacy", "B" if letter == "A" else "A")):
            votes = [r[key][code] for r in judges]
            result[goal] = {
                "votes": votes,
                "unanimous": all(votes),
                "disagree": votes[0] != votes[1],
            }
        decoded[key] = result
    output = {"reviewer_sha256": {name: review.sha(folder / name) for name in files}}
    for name in ("editorial", "missing_material"):
        selected = [
            key
            for key, state in categories.items()
            if (state == "need_evidence") == (name == "missing_material")
        ]
        counts = {"total": len(selected)}
        for goal in ("legacy", "v2"):
            group = [decoded[k][goal] for k in selected]
            counts[goal] = {
                "individual": [sum(r["votes"][i] for r in group) for i in range(2)],
                "both": sum(r["unanimous"] for r in group),
                "disagreements": sum(r["disagree"] for r in group),
            }
        output[name] = counts
        print(name, counts)
    review.save(folder / "judgment.json", {**output, "ratings": decoded})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("operation", choices=("freeze", "check", "judge"))
    parser.add_argument("sample", choices=("first", "second", "final", "acceptance"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.sample != "first":
        review.SAMPLE /= args.sample
    {"freeze": review.freeze, "check": review.check, "judge": summarize}[
        args.operation
    ](args.folder)

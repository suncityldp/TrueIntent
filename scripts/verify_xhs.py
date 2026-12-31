"""Evaluate paired notes, without feeding the issue type or pair labels into analysis."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from trueintent.xhs import Note, analyze


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(file, data):
    with file.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def run(out, dataset="acceptance"):
    out.mkdir(parents=True, exist_ok=False)
    path = ROOT / "examples/xhs" / (dataset + ".json")
    rows = json.loads(path.read_text(encoding="utf8"))
    predictions = out / "predictions.json"
    # Rank only by presence of the intended warning, not an arbitrary total.
    write(
        predictions,
        [
            [analyze(Note.model_validate(case[v])) for v in ("bad", "good")]
            for case in rows
        ],
    )
    frozen = {
        f.name: digest(f)
        for f in (path, Path(__file__), ROOT / "backend/trueintent/xhs.py", predictions)
    }
    write(out / "freeze.json", frozen)
    results = []
    for pair, (a, b) in zip(
        rows, json.loads(predictions.read_text(encoding="utf8")), strict=True
    ):

        def codes(item, issue=pair["issue"]):
            return [f["code"] for f in item["findings"] if f["category"] == issue]

        fields = [key for key in pair["good"] if pair["good"][key] != pair["bad"][key]]
        if len(fields) != 1:
            raise ValueError(pair["id"])
        results.append(
            {
                "id": pair["id"],
                "field": fields[0],
                "issue": pair["issue"],
                "bad": codes(a),
                "good": codes(b),
                "separated": bool(codes(a)) and not codes(b),
                "other_risks_good": [
                    f["code"]
                    for f in b["findings"]
                    if f["severity"] == "risk" and f["category"] != pair["issue"]
                ],
            }
        )
    output = {
        "pairs": len(rows),
        "target_detected": sum(bool(r["bad"]) for r in results),
        "target_false_positive": sum(bool(r["good"]) for r in results),
        "correct_direction": sum(r["separated"] for r in results),
        "any_risk_good": sum(
            b["status"] == "review"
            for _, b in json.loads(predictions.read_text(encoding="utf8"))
        ),
        "cases": results,
    }
    write(out / "results.json", output)
    print(json.dumps(output, ensure_ascii=False))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--dataset", choices=("acceptance", "fresh", "unseen"), default="acceptance"
    )
    args = parser.parse_args()
    run(args.out, args.dataset)

"""Export the existing Upworthy text baseline's holdout choices and counts."""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from marketbench.creative import fit_text_baseline, prepare_pairs, split_pairs  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("reference_report", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    data = args.source.read_bytes()
    reference = json.loads(args.reference_report.read_text(encoding="utf-8"))
    if hashlib.sha256(data).hexdigest() != reference["sha256"]:
        raise ValueError("Upworthy 数据哈希与原报告不一致")
    pairs, _ = prepare_pairs(pd.read_csv(args.source))
    train, test = split_pairs(pairs)
    if (len(train), len(test)) != (reference["split"]["train_pairs"], reference["split"]["test_pairs"]):
        raise ValueError("Upworthy 留出划分与原报告不一致")
    choices = fit_text_baseline(train)(test)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    prediction_path = args.output_dir / "upworthy-holdout-choices.csv"
    label_path = args.output_dir / "upworthy-holdout-counts.csv"
    pd.DataFrame({"id": test["test_id"].astype(str).to_numpy(), "choice": ["A" if value else "B" for value in choices]}).to_csv(prediction_path, index=False)
    pd.DataFrame({
        "id": test["test_id"].astype(str).to_numpy(),
        "impressions_a": test["impressions_a"].to_numpy(), "clicks_a": test["clicks_a"].to_numpy(),
        "impressions_b": test["impressions_b"].to_numpy(), "clicks_b": test["clicks_b"].to_numpy(),
    }).to_csv(label_path, index=False)
    manifest = {
        "source_sha256": reference["sha256"],
        "reference_report_sha256": hashlib.sha256(args.reference_report.read_bytes()).hexdigest(),
        "split": reference["split"],
        "prediction_sha256": hashlib.sha256(prediction_path.read_bytes()).hexdigest(),
        "label_sha256": hashlib.sha256(label_path.read_bytes()).hexdigest(),
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Upworthy same-image headline A/B holdout; observed click rates",
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

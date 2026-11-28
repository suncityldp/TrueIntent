"""Assemble verified prospective reconciliations into a reusable training batch."""

import argparse
import csv
import hashlib
import json
from io import StringIO
from pathlib import Path
from uuid import UUID

from . import business_forecasts
from .business_data import parse as parse_business_data
from .business_features import parse_feature_batch


def build(reconciliation_ids: list[UUID]) -> tuple[bytes, bytes, dict]:
    if len(reconciliation_ids) < 2 or len(set(reconciliation_ids)) != len(reconciliation_ids):
        raise ValueError("至少选择两个不同的冻结结果回流包")
    outcomes = []
    features = []
    sources = []
    expected_spec = None
    fields = None
    for reconciliation_id in reconciliation_ids:
        item = business_forecasts.get_reconciliation(reconciliation_id)
        if item is None:
            raise ValueError(f"结果回流不存在：{reconciliation_id}")
        path = business_forecasts.reconciliation_root() / str(reconciliation_id)
        report = item["report"]
        outcome_filename = f"outcomes-original{Path(report['outcome_source_filename']).suffix.lower()}"
        parsed = parse_business_data((path / outcome_filename).read_bytes(), report["outcome_source_filename"])
        if parsed["problems"]:
            raise ValueError(f"结果回流 {reconciliation_id} 的业务行无效")
        forecast = json.loads((path / "forecast.json").read_text(encoding="utf-8"))
        if "ssr" not in forecast["ai_feature_batches"]:
            raise ValueError(f"结果回流 {reconciliation_id} 缺少冻结 SSR 特征")
        feature_data = (path / "features-ssr.csv").read_bytes()
        batch = parse_feature_batch(feature_data, forecast["input_sha256"], parsed["rows"])
        spec = (batch["version"], batch["model_id"], batch["columns"])
        if expected_spec is not None and spec != expected_spec:
            raise ValueError("结果回流的 SSR 特征版本、模型或列不一致")
        expected_spec = spec
        reader = csv.DictReader(StringIO(feature_data.decode("utf-8-sig"), newline=""))
        if fields is not None and reader.fieldnames != fields:
            raise ValueError("结果回流的 SSR 特征文件列不一致")
        fields = reader.fieldnames
        features.extend(reader)
        outcomes.extend(parsed["rows"])
        sources.append({
            "reconciliation_id": str(reconciliation_id), "forecast_id": report["forecast_id"],
            "forecast_sha256": report["forecast_sha256"],
            "outcome_source_sha256": report["outcome_source_sha256"],
            "ssr_feature_sha256": hashlib.sha256(feature_data).hexdigest(),
            "rows": len(parsed["rows"]),
        })
    business_data = json.dumps(outcomes, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    merged = parse_business_data(business_data, "business-data.json")
    if merged["problems"] or merged["valid_rows"] != len(outcomes):
        raise ValueError("合并的结果行存在重复或无效字段")
    source_hash = hashlib.sha256(business_data).hexdigest()
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for feature in features:
        writer.writerow(feature | {"source_sha256": source_hash})
    feature_data = output.getvalue().encode("utf-8")
    batch = parse_feature_batch(feature_data, source_hash, merged["rows"])
    manifest = {
        "schema_version": "reconciliation-assembly-v1",
        "business_data_sha256": source_hash,
        "ssr_feature_sha256": hashlib.sha256(feature_data).hexdigest(),
        "ssr_feature_version": batch["version"],
        "ssr_model_id": batch["model_id"],
        "simulation_run_ids_declared": batch.get("simulation_run_ids", []),
        "rows": merged["valid_rows"], "sources": sources,
        "verification_status": "local_artifacts_checked_and_outcomes_rescored",
    }
    return business_data, feature_data, manifest


def assemble(reconciliation_ids: list[UUID], output: Path) -> dict:
    business_data, feature_data, manifest = build(reconciliation_ids)
    output.mkdir(parents=True, exist_ok=False)
    (output / "business-data.json").write_bytes(business_data)
    (output / "features-ssr.csv").write_bytes(feature_data)
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def verify(output: Path) -> dict:
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    business_data, feature_data, expected = build([UUID(source["reconciliation_id"]) for source in manifest["sources"]])
    if (manifest != expected or (output / "business-data.json").read_bytes() != business_data
            or (output / "features-ssr.csv").read_bytes() != feature_data):
        raise ValueError("组装包与来源回流或文件内容不一致")
    return manifest


def main():
    parser = argparse.ArgumentParser(description="汇集已冻结的预测回流，生成可导入的业务与 SSR 联合样本")
    parser.add_argument("reconciliation_ids", nargs="+", type=UUID)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(assemble(args.reconciliation_ids, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Persist and verify business forecast and outcome replay artifacts."""

import csv
import hashlib
import json
from io import StringIO
from pathlib import Path
from uuid import UUID, uuid4

from . import business_models, storage
from .aggregate_evaluation import evaluate
from .business_data import aggregate_labels_csv, parse as parse_business_data
from .business_predict import predict
from .business_reconcile import observed_ranking, reconcile_bytes, verify_forecast_package


def forecast_root() -> Path:
    return storage.DB_PATH.parent / "business-forecasts"


def reconciliation_root() -> Path:
    return storage.DB_PATH.parent / "business-reconciliations"


def create_forecast(model_id: UUID, model_name: str, input_data: bytes,
                    feature_files: list[bytes]) -> dict:
    model = business_models.get_model(model_id)
    if model is None:
        raise LookupError("业务模型不存在")
    if model_name not in model["manifest"]["prediction_sha256"]:
        raise ValueError("所选模型不在该训练清单中")
    artifact_id = uuid4()
    path = forecast_root() / str(artifact_id)
    predict(input_data, business_models.model_root() / str(model_id), model_name, path,
            feature_files, catalog_model_id=str(model_id))
    return get_forecast(artifact_id)


def get_forecast(artifact_id: UUID) -> dict | None:
    path = forecast_root() / str(artifact_id)
    if not (path / "forecast.json").exists():
        return None
    package = verify_forecast_package(path)
    forecast = package["forecast"]
    preview = list(csv.DictReader(StringIO(package["predictions"].decode("utf-8-sig"))))[:20]
    return {"id": str(artifact_id), "forecast": forecast,
            "forecast_sha256": package["forecast_hash"], "prediction_preview": preview}


def list_forecasts() -> list[dict]:
    root = forecast_root()
    if not root.exists():
        return []
    result = []
    for path in root.iterdir():
        if not path.is_dir() or not (path / "forecast.json").exists():
            continue
        item = get_forecast(UUID(path.name))
        result.append({"id": item["id"], "forecast_sha256": item["forecast_sha256"],
                       "forecast": item["forecast"]})
    return sorted(result, key=lambda item: item["forecast"]["prediction_time"], reverse=True)


def create_reconciliation(forecast_id: UUID, outcome_data: bytes, outcome_filename: str) -> dict:
    if get_forecast(forecast_id) is None:
        raise LookupError("冻结预测不存在")
    artifact_id = uuid4()
    path = reconciliation_root() / str(artifact_id)
    reconcile_bytes(forecast_root() / str(forecast_id), outcome_data, outcome_filename, path)
    return get_reconciliation(artifact_id)


def get_reconciliation(artifact_id: UUID) -> dict | None:
    path = reconciliation_root() / str(artifact_id)
    report_path = path / "evaluation.json"
    if not report_path.exists():
        return None
    report_data = report_path.read_bytes()
    checksum = (path / "evaluation.sha256").read_text(encoding="ascii").strip()
    if checksum != f"{hashlib.sha256(report_data).hexdigest()}  evaluation.json":
        raise ValueError("回流报告与 SHA-256 凭证不一致")
    report = json.loads(report_data)
    package = verify_forecast_package(path)
    if report["forecast_sha256"] != package["forecast_hash"] or report["forecast_id"] != package["forecast"]["forecast_id"]:
        raise ValueError("回流报告与冻结预测不一致")
    outcome_name = f"outcomes-original{Path(report['outcome_source_filename']).suffix.lower()}"
    outcome_data = (path / outcome_name).read_bytes()
    if hashlib.sha256(outcome_data).hexdigest() != report["outcome_source_sha256"]:
        raise ValueError("原始结果与回流报告 SHA-256 不一致")
    parsed = parse_business_data(outcome_data, report["outcome_source_filename"])
    if parsed["problems"]:
        raise ValueError("保存的原始结果存在无效行")
    labels, skipped = aggregate_labels_csv(parsed["rows"])
    if skipped or labels != (path / "aggregate-labels.csv").read_bytes():
        raise ValueError("聚合标签与原始结果不一致")
    rescored = evaluate(package["predictions"], labels)
    ranking = observed_ranking(package["predictions"], parsed["rows"])
    for field in ("metrics", "row_errors", "baseline_metrics", "prediction_interval_evaluation",
                  "log_loss_gain_vs_baseline", "paired_campaign_bootstrap_95pct_interval"):
        if report.get(field) != rescored.get(field):
            raise ValueError(f"回流报告 {field} 与独立复算不一致")
    if report["observed_marketing_ranking"] != ranking:
        raise ValueError("回流报告方案排序与独立复算不一致")
    return {"id": str(artifact_id), "report": report, "files": ["evaluation.json", "evaluation.sha256", outcome_name,
            "aggregate-labels.csv", "forecast.json", "forecast.sha256", "input.csv",
            "normalized-inputs.csv", "predictions.csv",
            *(f"features-{family}.csv" for family in package["feature_files"])]}


def list_reconciliations() -> list[dict]:
    root = reconciliation_root()
    if not root.exists():
        return []
    result = []
    for path in root.iterdir():
        if not path.is_dir() or not (path / "evaluation.json").exists():
            continue
        item = get_reconciliation(UUID(path.name))
        report = item["report"]
        result.append({"id": item["id"], "forecast_id": report["forecast_id"],
                       "created_at": report["created_at"], "rows": report["rows"],
                       "outcome_source_sha256": report["outcome_source_sha256"]})
    return sorted(result, key=lambda item: item["created_at"], reverse=True)

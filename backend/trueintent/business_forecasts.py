"""Persist and verify business forecast and outcome replay artifacts."""

import csv
import hashlib
import json
from io import BytesIO, StringIO
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from . import business_models, storage
from .aggregate_evaluation import evaluate
from .assignment_audit import audit_assignment_counts
from .business_data import aggregate_labels_csv, parse as parse_business_data
from .business_predict import predict
from .business_reconcile import (
    observed_assigned_outcome_contrasts,
    observed_funnel_metrics,
    observed_net_and_profit_ranking,
    observed_paid_rate_contrasts,
    observed_ranking,
    reconcile_bytes,
    verify_forecast_package,
)


def forecast_root() -> Path:
    return storage.DB_PATH.parent / "business-forecasts"


def reconciliation_root() -> Path:
    return storage.DB_PATH.parent / "business-reconciliations"


def create_forecast(model_id: UUID, model_name: str, input_data: bytes,
                    feature_files: list[bytes], preregistration_data: bytes | None = None) -> dict:
    model = business_models.get_model(model_id)
    if model is None:
        raise LookupError("业务模型不存在")
    if model_name not in model["manifest"]["prediction_sha256"]:
        raise ValueError("所选模型不在该训练清单中")
    artifact_id = uuid4()
    path = forecast_root() / str(artifact_id)
    predict(input_data, business_models.model_root() / str(model_id), model_name, path,
            feature_files, catalog_model_id=str(model_id), preregistration_data=preregistration_data)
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


def import_reconciliation(artifact_id: UUID) -> dict:
    item = get_reconciliation(artifact_id)
    if item is None:
        raise LookupError("结果回流不存在")
    report = item["report"]
    outcome_name = f"outcomes-original{Path(report['outcome_source_filename']).suffix.lower()}"
    data = (reconciliation_root() / str(artifact_id) / outcome_name).read_bytes()
    parsed = parse_business_data(data, report["outcome_source_filename"])
    return storage.save_business_import(report["outcome_source_sha256"],
                                        report["outcome_source_filename"], parsed["rows"], data)


def attach_assignment_audit(artifact_id: UUID, assignment_data: bytes) -> dict:
    item = get_reconciliation(artifact_id)
    if item is None:
        raise LookupError("结果回流不存在")
    path = reconciliation_root() / str(artifact_id)
    report = item["report"]
    outcome_name = f"outcomes-original{Path(report['outcome_source_filename']).suffix.lower()}"
    parsed = parse_business_data((path / outcome_name).read_bytes(), report["outcome_source_filename"])
    audit = audit_assignment_counts(assignment_data, parsed["rows"], report["outcome_source_sha256"])
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as zipped:
        zipped.writestr("assignment-log-original.csv", assignment_data)
        zipped.writestr("assignment-audit.json", json.dumps(audit, ensure_ascii=False, indent=2).encode("utf-8"))
    with (path / "assignment-audit.zip").open("xb") as target:
        target.write(archive.getvalue())
    return get_reconciliation(artifact_id)


def get_reconciliation(artifact_id: UUID) -> dict | None:
    path = reconciliation_root() / str(artifact_id)
    report_path = path / "evaluation.json"
    if not report_path.exists():
        return None
    report_data = report_path.read_bytes()
    checksum_path = path / "evaluation.sha256"
    if checksum_path.exists():
        checksum = checksum_path.read_text(encoding="ascii").strip()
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
    forecast = package["forecast"]
    label_target = "net_paid_rate" if forecast.get("prediction_target") == "aggregate_net_paid_user_rate" else "paid_rate"
    labels, skipped = aggregate_labels_csv(parsed["rows"], target=label_target)
    if skipped or labels != (path / "aggregate-labels.csv").read_bytes():
        raise ValueError("聚合标签与原始结果不一致")
    rescored = evaluate(package["predictions"], labels)
    ranking = observed_ranking(package["predictions"], parsed["rows"])
    rescored["observed_marketing_ranking"] = ranking
    # Validate immutable receipts with the arithmetic used at creation.
    legacy = "profit_method" not in report.get("observed_net_and_profit_ranking", {})
    if "observed_net_and_profit_ranking" in report:
        rescored["observed_net_and_profit_ranking"] = observed_net_and_profit_ranking(package["predictions"], parsed["rows"], legacy=legacy)
    if "observed_paid_rate_contrasts" in report:
        contrasts = observed_paid_rate_contrasts(package["predictions"], parsed["rows"])
        if "interval_method" not in report["observed_paid_rate_contrasts"]:
            contrasts.pop("interval_method")
            contrasts.pop("interval_assumption_status")
            for pair in contrasts["comparisons"]:
                pair.pop("observed_difference_95pct_interval_percentage_points")
        rescored["observed_paid_rate_contrasts"] = contrasts
    if "observed_funnel_metrics" in report:
        rescored["observed_funnel_metrics"] = observed_funnel_metrics(parsed["rows"], legacy=legacy)
    if "observed_assigned_outcome_contrasts" in report:
        rescored["observed_assigned_outcome_contrasts"] = observed_assigned_outcome_contrasts(parsed["rows"], legacy=legacy)
    if forecast.get("preregistration") is not None:
        rescored["preregistration"] = forecast["preregistration"]
    rescored.update(
        evaluation_status="exploratory_forecast_reconciliation",
        status_reason="仅校验本地冻结文件与用户提供结果的配对及指标；外部上线时间、随机分组、访客去重和来源仍需独立核验",
        forecast_id=forecast["forecast_id"], forecast_sha256=package["forecast_hash"],
        forecast_timing_status=forecast["evaluation_status"],
        model_capability_status=forecast.get("model_capability_status", "exploratory"),
        prediction_time=forecast["prediction_time"], model_sha256=forecast["model_sha256"],
        training_data_version=forecast["training_data_version"],
        outcome_source_filename=report["outcome_source_filename"],
        outcome_source_sha256=hashlib.sha256(outcome_data).hexdigest(),
        normalized_input_sha256=forecast["normalized_input_sha256"],
        id=report["id"], created_at=report["created_at"],
    )
    if report != rescored:
        raise ValueError("回流报告与独立复算不一致")
    audit_path = path / "assignment-audit.zip"
    assignment_audit = None
    if audit_path.exists():
        try:
            with ZipFile(audit_path) as zipped:
                if sorted(zipped.namelist()) != ["assignment-audit.json", "assignment-log-original.csv"]:
                    raise ValueError("分配核验包文件不完整")
                assignment_data = zipped.read("assignment-log-original.csv")
                saved_audit = json.loads(zipped.read("assignment-audit.json"))
        except (BadZipFile, KeyError, json.JSONDecodeError) as exc:
            raise ValueError("分配核验包损坏") from exc
        assignment_audit = audit_assignment_counts(assignment_data, parsed["rows"], report["outcome_source_sha256"])
        if saved_audit != assignment_audit:
            raise ValueError("分配核验报告与原始日志独立复算不一致")
    return {"id": str(artifact_id), "report": report,
            "integrity_status": "checksummed_and_recomputed" if checksum_path.exists() else "legacy_recomputed_no_checksum",
            "assignment_audit": assignment_audit,
            "business_import": storage.get_business_import(report["outcome_source_sha256"]),
            "files": ["evaluation.json", *(["evaluation.sha256"] if checksum_path.exists() else []), outcome_name,
            "aggregate-labels.csv", "forecast.json", "forecast.sha256", "input.csv",
            "normalized-inputs.csv", "predictions.csv",
            *(["assignment-audit.zip"] if audit_path.exists() else []),
            *(["preregistration.json"] if package["preregistration_data"] is not None else []),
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

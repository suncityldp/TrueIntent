"""Manage local business model artifacts and independently scored holdouts."""

import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid4

from . import storage
from .aggregate_evaluation import evaluate
from .business_features import parse_feature_batch
from .business_training import export


def model_root() -> Path:
    return storage.DB_PATH.parent / "business-models"


def score_holdout(path: Path, manifest: dict) -> dict:
    labels = (path / "test-labels.csv").read_bytes()
    evaluations = {}
    for name in manifest["prediction_sha256"]:
        predictions = (path / f"{name}-predictions.csv").read_bytes()
        report = evaluate(predictions, labels)
        evaluations[name] = {
            "metrics": report["metrics"],
            "prediction_interval_evaluation": report.get("prediction_interval_evaluation"),
        }
    return evaluations


def train_import(import_sha256: str, split: str, calibration: str,
                 prediction_interval_alpha: float | None, feature_files: list[bytes],
                 reconciliation_id: UUID | None = None,
                 *,
                 strategy: str = "oof_adaptive",
                 target: str = "paid_rate") -> dict:
    rows = storage.get_business_rows(import_sha256)
    if rows is None:
        raise ValueError("业务导入批次不存在")
    reconciliation = None
    feature_source_sha256 = import_sha256
    if reconciliation_id is not None:
        from . import business_forecasts
        reconciliation = business_forecasts.get_reconciliation(reconciliation_id)
        if reconciliation is None or reconciliation["report"]["outcome_source_sha256"] != import_sha256:
            raise ValueError("回流包与所选业务导入批次不匹配")
        if not feature_files:
            raise ValueError("选择回流包训练时须提供已冻结的 AI 特征文件")
        frozen = business_forecasts.reconciliation_root() / str(reconciliation_id)
        feature_source_sha256 = json.loads((frozen / "forecast.json").read_text(encoding="utf-8"))["input_sha256"]
    batches = {}
    source_files = {}
    for data in feature_files:
        batch = parse_feature_batch(data, feature_source_sha256, rows, canonical_journey=reconciliation is None)
        if batch["family"] in batches:
            raise ValueError(f"重复的 AI 特征族：{batch['family']}")
        if reconciliation is not None:
            if f"features-{batch['family']}.csv" not in reconciliation["files"] or data != (frozen / f"features-{batch['family']}.csv").read_bytes():
                raise ValueError(f"{batch['family']} 特征文件不是所选回流包的冻结原文件")
            batch["frozen_reconciliation_id"] = str(reconciliation_id)
            batch["forecast_sha256"] = reconciliation["report"]["forecast_sha256"]
        batches[batch["family"]] = batch
        source_files[batch["family"]] = data
    model_id = str(uuid4())
    path = model_root() / model_id
    manifest = export(rows, import_sha256, split, path, calibration=calibration,
                      ai_feature_batches=batches, prediction_interval_alpha=prediction_interval_alpha,
                      strategy=strategy, target=target)
    for family, data in source_files.items():
        (path / f"features-{family}.csv").write_bytes(data)
    evaluations = score_holdout(path, manifest)
    summary = {"id": model_id, "manifest": manifest, "holdout_evaluations": evaluations}
    (path / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def list_models() -> list[dict]:
    root = model_root()
    if not root.exists():
        return []
    summaries = []
    for path in root.iterdir():
        if not path.is_dir() or not (path / "summary.json").exists():
            continue
        summary = json.loads((path / "summary.json").read_text(encoding="utf-8"))
        manifest = summary["manifest"]
        summaries.append({
            "id": summary["id"], "created_at": manifest["created_at"],
            "source_sha256": manifest["source_sha256"], "split": manifest["split"],
            "evaluation_status": manifest["evaluation_status"],
            "models": list(manifest["prediction_sha256"]),
        })
    return sorted(summaries, key=lambda item: item["created_at"], reverse=True)


def get_model(model_id: UUID) -> dict | None:
    path = model_root() / str(model_id)
    summary_path = path / "summary.json"
    if not summary_path.exists():
        return None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    manifest = summary["manifest"]
    manifest_data = (path / "manifest.json").read_bytes()
    if json.loads(manifest_data) != manifest:
        raise ValueError("模型汇总与训练清单不一致")
    for filename, expected in [("models.joblib", manifest["model_sha256"]),
                               ("test-labels.csv", manifest["test_label_sha256"])]:
        if hashlib.sha256((path / filename).read_bytes()).hexdigest() != expected:
            raise ValueError(f"{filename} 与训练清单 SHA-256 不一致")
    for name, expected in manifest["prediction_sha256"].items():
        if hashlib.sha256((path / f"{name}-predictions.csv").read_bytes()).hexdigest() != expected:
            raise ValueError(f"{name} 预测文件与训练清单 SHA-256 不一致")
    for family, metadata in manifest["ai_feature_batches"].items():
        if hashlib.sha256((path / f"features-{family}.csv").read_bytes()).hexdigest() != metadata["sha256"]:
            raise ValueError(f"{family} 特征文件与训练清单 SHA-256 不一致")
        if "frozen_reconciliation_id" in metadata:
            from . import business_forecasts
            reconciliation_id = UUID(metadata["frozen_reconciliation_id"])
            reconciliation = business_forecasts.get_reconciliation(reconciliation_id)
            if reconciliation is None or reconciliation["report"]["forecast_sha256"] != metadata["forecast_sha256"] or reconciliation["report"]["outcome_source_sha256"] != manifest["source_sha256"]:
                raise ValueError(f"{family} 特征来源回流包与训练清单不一致")
            if (business_forecasts.reconciliation_root() / str(reconciliation_id) / f"features-{family}.csv").read_bytes() != (path / f"features-{family}.csv").read_bytes():
                raise ValueError(f"{family} 训练特征与回流包冻结原文件不一致")
    if score_holdout(path, manifest) != summary["holdout_evaluations"]:
        raise ValueError("模型留出指标与冻结预测及标签复算不一致")
    return summary

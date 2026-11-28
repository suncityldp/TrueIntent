"""Freeze exploratory paid-rate predictions before importing outcome counts."""

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO, StringIO
from pathlib import Path
from uuid import uuid4

import joblib
import numpy as np
from pydantic import ValidationError

from .business_data import BusinessPredictionInput, PREDICTION_FIELDS, prediction_row_id
from .business_training import _logit, feature_frame


MODELS = ("historical", "channel_audience_smoothed", "logistic", "catboost",
          "logistic_platt", "logistic_isotonic", "catboost_platt", "catboost_isotonic")


def parse_inputs(data: bytes) -> list[dict]:
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("事前预测输入须为 UTF-8 CSV") from exc
    reader = csv.DictReader(StringIO(source, newline=""))
    headers = reader.fieldnames
    if headers is None or len(headers) != len(set(headers)) or set(headers) not in (set(PREDICTION_FIELDS), {"id"} | set(PREDICTION_FIELDS)):
        raise ValueError("事前预测输入只允许稳定 id 和事前字段；不能包含结果计数")
    records = list(reader)
    if not records or any(None in record or any(value is None for value in record.values()) for record in records):
        raise ValueError("事前预测输入存在空行、缺少字段值或多余列")
    rows = []
    seen = set()
    for record in records:
        values = {field: record[field] for field in PREDICTION_FIELDS}
        if values["assignment_unit"] == "":
            values["assignment_unit"] = None
        try:
            row = BusinessPredictionInput.model_validate(values).model_dump(mode="json")
        except ValidationError as exc:
            raise ValueError(f"事前预测输入 {record.get('id', '无 ID 行')} 无效：{'; '.join(error['msg'] for error in exc.errors())}") from exc
        row_id = prediction_row_id(row)
        if "id" in record and row_id != record["id"]:
            raise ValueError(f"事前预测输入 {record['id']} 与字段快照不匹配")
        if row_id in seen:
            raise ValueError(f"事前预测输入 id 重复：{row_id}")
        seen.add(row_id)
        rows.append(row)
    return rows


def predict(input_data: bytes, model_dir: Path, model_name: str, output: Path) -> dict:
    if model_name not in MODELS:
        raise ValueError(f"模型须为：{', '.join(MODELS)}")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("预测输出目录必须为空，以免覆盖已冻结的预测")
    rows = parse_inputs(input_data)
    manifest_data = (model_dir / "manifest.json").read_bytes()
    manifest = json.loads(manifest_data)
    model_data = (model_dir / "models.joblib").read_bytes()
    model_sha256 = hashlib.sha256(model_data).hexdigest()
    if model_sha256 != manifest["model_sha256"]:
        raise ValueError("模型文件与训练清单 SHA-256 不一致")
    models = joblib.load(BytesIO(model_data))
    if models["feature_version"] != manifest["feature_version"]:
        raise ValueError("模型特征版本与训练清单不一致")
    if model_name.endswith(("_platt", "_isotonic")):
        base, calibration = model_name.rsplit("_", 1)
        if base not in models["calibrators"]:
            raise ValueError(f"模型文件未包含 {model_name} 校准器")
    else:
        base, calibration = model_name, None
    if base == "historical":
        values = np.full(len(rows), models["global_rate"])
    elif base == "channel_audience_smoothed":
        values = np.asarray([
            (models["segment_totals"].get((row["channel"], row["audience_id"]), (0, 0))[0]
             + 20 * models["global_rate"])
            / (models["segment_totals"].get((row["channel"], row["audience_id"]), (0, 0))[1] + 20)
            for row in rows
        ])
    else:
        values = models[base].predict_proba(feature_frame(rows))[:, 1]
    if calibration == "platt":
        values = models["calibrators"][base]["platt"].predict_proba(_logit(values))[:, 1]
    elif calibration == "isotonic":
        values = models["calibrators"][base]["isotonic"].predict(values)
    interval = models["prediction_interval"]
    radius = interval["radius_by_model"][model_name] if interval else None
    csv_output = StringIO(newline="")
    writer = csv.writer(csv_output)
    writer.writerow(("id", "probability", "baseline_probability", "lower_probability", "upper_probability")
                    if radius is not None else ("id", "probability", "baseline_probability"))
    for row, value in zip(rows, values, strict=True):
        record = (prediction_row_id(row), float(value), models["global_rate"])
        if radius is not None:
            record += (max(0.0, float(value) - radius), min(1.0, float(value) + radius))
        writer.writerow(record)
    prediction_data = csv_output.getvalue().encode("utf-8")
    normalized_output = StringIO(newline="")
    normalized_writer = csv.DictWriter(normalized_output, fieldnames=("id",) + PREDICTION_FIELDS)
    normalized_writer.writeheader()
    for row in rows:
        normalized_writer.writerow({"id": prediction_row_id(row), **{field: row[field] if row[field] is not None else "" for field in PREDICTION_FIELDS}})
    normalized_data = normalized_output.getvalue().encode("utf-8")
    forecast = {
        "forecast_id": str(uuid4()), "prediction_time": datetime.now(timezone.utc).isoformat(),
        "evaluation_status": "exploratory_local_lock", "prediction_target": "aggregate_paid_user_rate",
        "status_reason": "模型尚未在目标业务独立实验中验证；本地时间与 SHA-256 须结合外部上线记录核对",
        "input_sha256": hashlib.sha256(input_data).hexdigest(),
        "normalized_input_sha256": hashlib.sha256(normalized_data).hexdigest(),
        "input_rows": len(rows), "input_ids": [prediction_row_id(row) for row in rows],
        "target_audiences": sorted({row["audience_id"] for row in rows}),
        "measurement_start_dates": sorted({row["measurement_start"] for row in rows}),
        "prediction_model_version": f"{model_name}:{model_sha256}",
        "feature_version": manifest["feature_version"],
        "calibration_version": manifest["calibration"]["versions"].get(calibration) if calibration else None,
        "training_data_version": manifest["source_sha256"],
        "training_manifest_sha256": hashlib.sha256(manifest_data).hexdigest(),
        "model_sha256": model_sha256, "prediction_sha256": hashlib.sha256(prediction_data).hexdigest(),
        "prediction_interval": {"method": manifest["prediction_interval"]["method"],
                                "alpha": interval["alpha"], "radius": radius} if interval else None,
        "evaluation_protocol": "聚合标签回流后按稳定 id 独立复算；正式科学验收需另行预注册",
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "input.csv").write_bytes(input_data)
    (output / "normalized-inputs.csv").write_bytes(normalized_data)
    (output / "predictions.csv").write_bytes(prediction_data)
    forecast_data = json.dumps(forecast, ensure_ascii=False, indent=2).encode("utf-8")
    (output / "forecast.json").write_bytes(forecast_data)
    (output / "forecast.sha256").write_text(hashlib.sha256(forecast_data).hexdigest() + "  forecast.json\n", encoding="ascii")
    return forecast


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="用已训练业务基线冻结无结果列的新方案预测")
    parser.add_argument("input_csv", type=Path)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    forecast = predict(args.input_csv.read_bytes(), args.model_dir, args.model, args.output)
    print(json.dumps({"forecast_id": forecast["forecast_id"], "prediction_time": forecast["prediction_time"],
                      "forecast_sha256": hashlib.sha256((args.output / "forecast.json").read_bytes()).hexdigest()}, ensure_ascii=False))

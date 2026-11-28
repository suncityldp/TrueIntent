import csv
import hashlib
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path
from datetime import datetime, timezone

import joblib
import pytest
from catboost import CatBoostClassifier

from marketbench.business_data import prediction_inputs_csv
from marketbench.business_predict import parse_inputs, predict
from marketbench.business_features import parse_feature_batch, parse_prospective_feature_batch
from marketbench.business_training import CATEGORICAL, _binomial_training, export, feature_frame, split_rows
from test_business_features import feature_csv
from test_business_training import synthetic_rows


def test_saved_business_model_predicts_without_outcomes_and_freezes_artifacts(tmp_path):
    rows = synthetic_rows()
    model_dir = tmp_path / "model"
    export(rows, "synthetic-sha", "experiment", model_dir, catboost_iterations=10,
           calibration="both", prediction_interval_alpha=0.25)
    _, test_rows, _, _ = split_rows(rows, "experiment")
    input_data = prediction_inputs_csv(test_rows)
    assert all("paid_users" not in row for row in csv.DictReader(StringIO(input_data.decode())))
    assert len(parse_inputs(input_data)) == len(test_rows)
    for name in ("historical", "logistic_platt", "catboost_isotonic"):
        output = tmp_path / name
        forecast = predict(input_data, model_dir, name, output)
        frozen = (output / "predictions.csv").read_bytes()
        assert frozen == (model_dir / f"{name}-predictions.csv").read_bytes()
        assert forecast["model_sha256"] == hashlib.sha256((model_dir / "models.joblib").read_bytes()).hexdigest()
        assert forecast["prediction_interval"]["alpha"] == 0.25
        assert hashlib.sha256((output / "forecast.json").read_bytes()).hexdigest() in (output / "forecast.sha256").read_text()
        with pytest.raises(ValueError, match="必须为空"):
            predict(input_data, model_dir, name, output)


def test_business_predict_cli_and_boundary_reject_outcome_columns_or_changed_model(tmp_path):
    rows = synthetic_rows()
    model_dir = tmp_path / "model"
    export(rows, "synthetic-sha", "sku", model_dir, catboost_iterations=10)
    _, test_rows, _, _ = split_rows(rows, "sku")
    input_data = prediction_inputs_csv(test_rows)
    input_path = tmp_path / "new-input.csv"
    records = list(csv.DictReader(StringIO(input_data.decode())))
    without_ids = StringIO()
    writer = csv.DictWriter(without_ids, fieldnames=list(records[0])[1:])
    writer.writeheader()
    writer.writerows([{key: value for key, value in row.items() if key != "id"} for row in records])
    input_path.write_bytes(without_ids.getvalue().encode())
    output = tmp_path / "forecast"
    environment = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    result = subprocess.run([sys.executable, "-m", "marketbench.business_predict", str(input_path),
                             "--model-dir", str(model_dir), "--model", "logistic", "--output", str(output)],
                            env=environment, capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(result.stdout)["forecast_id"] == json.loads((output / "forecast.json").read_text(encoding="utf-8"))["forecast_id"]
    assert json.loads((output / "forecast.json").read_text(encoding="utf-8"))["prediction_interval"] is None
    assert (output / "normalized-inputs.csv").read_bytes() == input_data

    with_outcomes = StringIO()
    writer = csv.DictWriter(with_outcomes, fieldnames=list(records[0]) + ["paid_users"])
    writer.writeheader()
    writer.writerows([row | {"paid_users": 1} for row in records])
    with pytest.raises(ValueError, match="不能包含结果计数"):
        parse_inputs(with_outcomes.getvalue().encode())
    changed = input_data.replace(test_rows[0]["marketing_copy"].encode(), b"changed-copy", 1)
    with pytest.raises(ValueError, match="字段快照不匹配"):
        parse_inputs(changed)
    (model_dir / "models.joblib").write_bytes((model_dir / "models.joblib").read_bytes() + b"changed")
    with pytest.raises(ValueError, match="SHA-256 不一致"):
        predict(input_data, model_dir, "logistic", tmp_path / "other")


def test_future_example_without_outcomes_can_be_scored(tmp_path, monkeypatch):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 28, tzinfo=timezone.utc)

    monkeypatch.setattr("marketbench.business_predict.datetime", FixedDatetime)
    model_dir = tmp_path / "model"
    export(synthetic_rows(), "synthetic-sha", "experiment", model_dir, catboost_iterations=10)
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    input_data = example.read_bytes()
    forecast = predict(input_data, model_dir, "logistic", tmp_path / "future")
    assert forecast["input_rows"] == 2
    assert forecast["measurement_start_dates"] == ["2026-12-05"]
    assert forecast["evaluation_status"] == "exploratory_local_lock"
    assert forecast["model_capability_status"] == "exploratory"
    assert len(forecast["input_ids"]) == 2
    feature_example = example.with_name("business-prospective-ssr-example.csv").read_bytes()
    batch = parse_prospective_feature_batch(feature_example, hashlib.sha256(input_data).hexdigest(),
                                            parse_inputs(input_data))
    assert len(batch["values"]) == 2
    for start, expected_status in (("2026-11-28", "same_day_timing_unverified"),
                                   ("2026-11-27", "retrospective_replay")):
        dated_rows = [{**row, "available_at": "2026-11-26", "measurement_start": start,
                       "measurement_end": start} for row in parse_inputs(input_data)]
        dated_csv = StringIO(newline="")
        writer = csv.DictWriter(dated_csv, fieldnames=list(dated_rows[0]))
        writer.writeheader()
        writer.writerows(dated_rows)
        dated_forecast = predict(dated_csv.getvalue().encode(), model_dir, "logistic", tmp_path / expected_status)
        assert dated_forecast["evaluation_status"] == expected_status


def test_legacy_catboost_model_accepts_old_prediction_csv(tmp_path):
    rows = synthetic_rows()
    model_dir = tmp_path / "model"
    export(rows, "synthetic-sha", "experiment", model_dir, catboost_iterations=10)
    training, _, _, _ = split_rows(rows, "experiment")
    frame = feature_frame(training).drop(columns="segment_id")
    expanded, outcomes, weights = _binomial_training(frame, training)
    old_catboost = CatBoostClassifier(iterations=10, depth=5, learning_rate=0.03,
                                      loss_function="Logloss", random_seed=42, thread_count=4,
                                      verbose=False, allow_writing_files=False)
    old_catboost.fit(expanded, outcomes, sample_weight=weights,
                     cat_features=[name for name in CATEGORICAL if name != "segment_id"])
    models_path = model_dir / "models.joblib"
    models = joblib.load(models_path)
    models["catboost"] = old_catboost
    models["feature_version"] = "business-basic-v1"
    joblib.dump(models, models_path)
    manifest_path = model_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["feature_version"] = "business-basic-v1"
    manifest["model_sha256"] = hashlib.sha256(models_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    legacy_csv = (Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv").read_bytes()
    forecast = predict(legacy_csv, model_dir, "catboost", tmp_path / "forecast")
    assert forecast["feature_version"] == "business-basic-v1"
    assert forecast["input_rows"] == 2


def test_saved_ai_enhanced_model_predicts_same_frozen_rows_from_new_feature_files(tmp_path):
    rows = synthetic_rows()
    ssr_columns = {"ssr_p1": 0.1, "ssr_p2": 0.2,
                   "ssr_p3": lambda row: 0.4 - int(row["campaign_id"].split("-")[1]) * 0.02,
                   "ssr_p4": 0.2,
                   "ssr_p5": lambda row: 0.1 + int(row["campaign_id"].split("-")[1]) * 0.02}
    content_columns = {"content_embedding_000": lambda row: int(row["campaign_id"].split("-")[1]) / 10,
                       "content_embedding_001": lambda row: 1 if row["variant_id"] == "B" else 0}
    batches = {
        "ssr": parse_feature_batch(feature_csv(rows, "ssr", ssr_columns), "synthetic-sha", rows),
        "content_embedding": parse_feature_batch(feature_csv(rows, "content_embedding", content_columns), "synthetic-sha", rows),
    }
    model_dir = tmp_path / "model"
    export(rows, "synthetic-sha", "sku", model_dir, catboost_iterations=10,
           prediction_interval_alpha=0.25, ai_feature_batches=batches)
    _, test_rows, _, _ = split_rows(rows, "sku")
    input_data = prediction_inputs_csv(test_rows)
    input_sha = hashlib.sha256(input_data).hexdigest()
    ssr_data = feature_csv(test_rows, "ssr", ssr_columns, source=input_sha)
    content_data = feature_csv(test_rows, "content_embedding", content_columns, source=input_sha)
    for name, files in (("logistic_plus_ssr", [ssr_data]),
                        ("logistic_plus_content_embedding_ssr", [content_data, ssr_data])):
        output = tmp_path / name
        forecast = predict(input_data, model_dir, name, output, files)
        assert (output / "predictions.csv").read_bytes() == (model_dir / f"{name}-predictions.csv").read_bytes()
        expected_families = {"ssr"} if name == "logistic_plus_ssr" else {"ssr", "content_embedding"}
        assert set(forecast["ai_feature_batches"]) == expected_families
        assert (output / "features-ssr.csv").read_bytes() == ssr_data
        assert forecast["prediction_interval"]["alpha"] == 0.25
    with pytest.raises(ValueError, match="需要事前 AI 特征族"):
        predict(input_data, model_dir, "logistic_plus_content_embedding_ssr", tmp_path / "missing", [ssr_data])
    with pytest.raises(ValueError, match="来源哈希"):
        predict(input_data, model_dir, "logistic_plus_ssr", tmp_path / "wrong-source",
                [ssr_data.replace(input_sha.encode(), b"wrong-source")])
    with pytest.raises(ValueError, match="模型 ID"):
        predict(input_data, model_dir, "logistic_plus_ssr", tmp_path / "wrong-model",
                [ssr_data.replace(b"synthetic-model", b"other-model")])

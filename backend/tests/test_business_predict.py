import csv
import hashlib
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

from marketbench.business_data import prediction_inputs_csv
from marketbench.business_predict import parse_inputs, predict
from marketbench.business_training import export, split_rows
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
        assert forecast["evaluation_status"] == "exploratory_local_lock"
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


def test_future_example_without_outcomes_can_be_scored(tmp_path):
    model_dir = tmp_path / "model"
    export(synthetic_rows(), "synthetic-sha", "experiment", model_dir, catboost_iterations=10)
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    forecast = predict(example.read_bytes(), model_dir, "logistic", tmp_path / "future")
    assert forecast["input_rows"] == 2
    assert forecast["measurement_start_dates"] == ["2026-12-05"]
    assert len(forecast["input_ids"]) == 2

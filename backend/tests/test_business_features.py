import csv
import hashlib
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

from marketbench.aggregate_evaluation import evaluate
from marketbench import storage
from marketbench.business_data import parse, prediction_row_id
from marketbench.business_features import parse_feature_batch
from marketbench.business_training import train
from test_business_training import synthetic_rows


def feature_csv(rows, family, columns, source="synthetic-sha"):
    output = StringIO()
    fields = ["id", "source_sha256", "feature_family", "feature_version", "model_id", "feature_available_at", *columns]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        values = {key: value(row) if callable(value) else value for key, value in columns.items()}
        writer.writerow({
            "id": prediction_row_id(row), "source_sha256": source, "feature_family": family,
            "feature_version": "test-v1", "model_id": "synthetic-model",
            "feature_available_at": "2025-12-01T10:00:00+08:00", **values,
        })
    return output.getvalue().encode()


def test_business_feature_files_join_by_stable_id_and_track_source():
    rows = synthetic_rows()
    ssr = parse_feature_batch(feature_csv(list(reversed(rows)), "ssr", {
        "ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.3, "ssr_p4": 0.2, "ssr_p5": 0.2,
    }), "synthetic-sha", rows)
    content = parse_feature_batch(feature_csv(rows, "content_embedding", {
        "content_embedding_000": 0.4, "content_embedding_001": -0.2,
    }), "synthetic-sha", rows)
    assert ssr["family"] == "ssr"
    assert len(ssr["values"]) == len(rows)
    assert ssr["values"][prediction_row_id(rows[0])]["ssr_p5"] == 0.2
    assert content["columns"] == ("content_embedding_000", "content_embedding_001")
    assert len(content["sha256"]) == 64


def test_checked_in_fictional_ssr_example_matches_business_example():
    examples = Path(__file__).resolve().parents[2] / "examples"
    business = parse((examples / "business-data-example.csv").read_bytes())
    batch = parse_feature_batch((examples / "business-ai-ssr-example.csv").read_bytes(),
                                business["sha256"], business["rows"])
    assert len(batch["values"]) == 2
    assert batch["model_id"] == "fictional-model"


@pytest.mark.parametrize("family,column,value", [
    ("llm", "llm_score", 0.6),
    ("direct", "direct_intent_score", 3.5),
])
def test_scalar_ai_feature_families_accept_their_documented_range(family, column, value):
    rows = synthetic_rows()
    batch = parse_feature_batch(feature_csv(rows, family, {column: value}), "synthetic-sha", rows)
    assert batch["values"][prediction_row_id(rows[0])][column] == value


@pytest.mark.parametrize("mutate", [
    lambda data: data.replace(b"synthetic-sha", b"wrong-source"),
    lambda data: data.replace(b"2025-12-01T10:00:00+08:00", b"2026-06-01T10:00:00+08:00"),
    lambda data: data.replace(b"0.3,0.2,0.2", b"0.4,0.2,0.2"),
    lambda data: data.replace(b"ssr_p5\r\n", b"ssr_p5,paid_users\r\n"),
])
def test_business_feature_file_rejects_wrong_source_time_distribution_or_label(mutate):
    rows = synthetic_rows()
    data = feature_csv(rows, "ssr", {"ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.3, "ssr_p4": 0.2, "ssr_p5": 0.2})
    with pytest.raises(ValueError):
        parse_feature_batch(mutate(data), "synthetic-sha", rows)


def test_ai_feature_ablation_uses_same_heldout_rows_as_basic_model():
    rows = synthetic_rows()
    ssr = parse_feature_batch(feature_csv(rows, "ssr", {
        "ssr_p1": 0.1, "ssr_p2": 0.2,
        "ssr_p3": lambda row: 0.4 - int(row["campaign_id"].split("-")[1]) * 0.02,
        "ssr_p4": 0.2,
        "ssr_p5": lambda row: 0.1 + int(row["campaign_id"].split("-")[1]) * 0.02,
    }), "synthetic-sha", rows)
    content = parse_feature_batch(feature_csv(rows, "content_embedding", {
        "content_embedding_000": lambda row: int(row["campaign_id"].split("-")[1]) / 10,
        "content_embedding_001": lambda row: 1 if row["variant_id"] == "B" else 0,
    }), "synthetic-sha", rows)
    manifest, models, labels, predictions = train(rows, "synthetic-sha", "sku", catboost_iterations=10,
                                                   calibration="both", ai_feature_batches={"ssr": ssr, "content_embedding": content})
    for name in ("logistic", "logistic_plus_ssr", "logistic_plus_content_embedding",
                 "logistic_plus_content_embedding_ssr"):
        prediction_ids = {row["id"] for row in csv.DictReader(StringIO(predictions[name].decode()))}
        assert prediction_ids == set(manifest["test_ids"])
        assert evaluate(predictions[name], labels)["rows"] == len(manifest["test_ids"])
    assert set(models["ablation_logistic"]) == {"ssr", "content_embedding", "content_embedding_ssr"}
    assert manifest["ai_feature_batches"]["ssr"]["model_id"] == "synthetic-model"
    baseline = [float(row["probability"]) for row in csv.DictReader(StringIO(predictions["logistic"].decode()))]
    augmented = [float(row["probability"]) for row in csv.DictReader(StringIO(predictions["logistic_plus_ssr"].decode()))]
    assert any(abs(first - second) > 1e-6 for first, second in zip(baseline, augmented))


def test_ai_feature_file_requires_all_eligible_ids():
    rows = synthetic_rows()
    data = feature_csv(rows[:-1], "llm", {"llm_score": 0.5})
    with pytest.raises(ValueError, match="id 不一致"):
        parse_feature_batch(data, "synthetic-sha", rows)


def test_feature_ablation_cli_exports_predictions_from_imported_batch(tmp_path, monkeypatch):
    rows = synthetic_rows()
    raw = json.dumps(rows, ensure_ascii=False).encode()
    checksum = hashlib.sha256(raw).hexdigest()
    database = tmp_path / "business.sqlite3"
    monkeypatch.setattr(storage, "DB_PATH", database)
    storage.save_business_import(checksum, "synthetic.json", rows, raw)
    feature_path = tmp_path / "ssr.csv"
    feature_path.write_bytes(feature_csv(rows, "ssr", {
        "ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.3, "ssr_p4": 0.2, "ssr_p5": 0.2,
    }, source=checksum))
    output = tmp_path / "ablation"
    environment = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1]), "MARKETBENCH_DB": str(database)}
    subprocess.run([sys.executable, "-m", "marketbench.business_training", checksum,
                    "--split", "sku", "--feature-file", str(feature_path), "--output", str(output)],
                   env=environment, check=True, capture_output=True, text=True, timeout=30)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ai_feature_batches"]["ssr"]["sha256"] == hashlib.sha256(feature_path.read_bytes()).hexdigest()
    assert (output / "logistic_plus_ssr-predictions.csv").exists()

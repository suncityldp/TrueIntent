import asyncio
import csv
from datetime import datetime, timezone
import hashlib
from io import StringIO
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from trueintent import storage
from trueintent.api import app
from trueintent.business_assembly import assemble, verify
from trueintent.business_data import parse as parse_business_data, prediction_inputs_csv
from trueintent.business_features import parse_feature_batch, parse_prospective_feature_batch
from trueintent.business_predict import parse_inputs
from trueintent.models import ExperimentInput
from trueintent.runner import run

from test_workflow import FakeClient, experiment
from test_business_features import feature_csv
from test_business_training import synthetic_rows


INPUT_PATH = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"


class _FixedPrelaunchDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 11, 28, tzinfo=timezone.utc)


def _pin_prelaunch_clock(monkeypatch):
    monkeypatch.setattr("trueintent.runner.datetime", _FixedPrelaunchDatetime)
    monkeypatch.setattr("trueintent.business_predict.datetime", _FixedPrelaunchDatetime)


def _matching_experiment():
    payload = experiment().model_dump(by_alias=True)
    payload["product"].update(title="家用变频空调", description="1.5 匹一级能效", benefits="补贴资格以页面规则为准；免费送装")
    payload["variants"][0]["copy"] = "突出到手价"
    payload["variants"][1]["copy"] = "突出送装服务"
    payload["variants"][1]["offer"] = {"final_price": 3099, "benefits": "补贴资格以页面规则为准；免费送装"}
    return ExperimentInput.model_validate(payload)


def test_saved_simulation_exports_prospective_ssr_with_run_provenance(tmp_path, monkeypatch):
    _pin_prelaunch_clock(monkeypatch)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "features.sqlite3")
    result = asyncio.run(run(_matching_experiment(), FakeClient()))
    storage.save(result)
    source = INPUT_PATH.read_bytes()
    response = TestClient(app).post(f"/api/experiments/{result['id']}/ssr-features", files={"file": ("proposals.csv", source)})
    assert response.status_code == 200, response.text
    rows = list(csv.DictReader(StringIO(response.content.decode("utf-8"))))
    assert len(rows) == 2
    assert {row["simulation_run_id"] for row in rows} == {result["id"]}
    assert {row["source_sha256"] for row in rows} == {hashlib.sha256(source).hexdigest()}
    assert {row["feature_version"] for row in rows} == {rows[0]["feature_version"]}
    batch = parse_prospective_feature_batch(response.content, hashlib.sha256(source).hexdigest(), parse_inputs(source))
    assert batch["simulation_run_id"] == result["id"]
    assert batch["simulation_run_ids"] == [result["id"]]
    assert batch["family"] == "ssr"

    rows[1]["simulation_run_id"] = "another-saved-run"
    mixed_output = StringIO(newline="")
    writer = csv.DictWriter(mixed_output, fieldnames=rows[0].keys())
    writer.writeheader(); writer.writerows(rows)
    mixed = parse_prospective_feature_batch(mixed_output.getvalue().encode(), hashlib.sha256(source).hexdigest(), parse_inputs(source))
    assert mixed["simulation_run_ids"] == sorted([result["id"], "another-saved-run"])
    assert "simulation_run_id" not in mixed

    for old, new in [("突出送装服务", "新的文案"), ("3099", "3199"),
                     ("家用变频空调", "另一商品"), ("1.5 匹一级能效", "2 匹一级能效"),
                     ("免费送装", "需付安装费")]:
        changed = source.replace(old.encode(), new.encode(), 1)
        mismatch = TestClient(app).post(f"/api/experiments/{result['id']}/ssr-features", files={"file": ("changed.csv", changed)})
        assert mismatch.status_code == 422
        assert "不一致" in mismatch.json()["detail"]

    too_early = source.replace(b"2026-12-05", b"2026-11-01")
    invalid_time = TestClient(app).post(f"/api/experiments/{result['id']}/ssr-features", files={"file": ("early.csv", too_early)})
    assert invalid_time.status_code == 422
    assert "统计开始日期" in invalid_time.json()["detail"]


def test_saved_simulation_feature_reaches_enhanced_forecast_and_outcome_reconciliation(tmp_path, monkeypatch):
    _pin_prelaunch_clock(monkeypatch)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "workflow.sqlite3")
    client = TestClient(app)
    result = asyncio.run(run(_matching_experiment(), FakeClient()))
    storage.save(result)
    outcomes = (INPUT_PATH.parent / "business-assigned-outcome-example.csv").read_bytes()
    proposals = prediction_inputs_csv(parse_business_data(outcomes)["rows"])
    exported = client.post(f"/api/experiments/{result['id']}/ssr-features",
                           files={"file": ("proposals.csv", proposals)})
    assert exported.status_code == 200, exported.text
    generated = next(csv.DictReader(StringIO(exported.content.decode())))

    historical = synthetic_rows()
    source = StringIO(newline="")
    writer = csv.DictWriter(source, fieldnames=historical[0].keys())
    writer.writeheader(); writer.writerows(historical)
    imported = client.post("/api/business-data/imports", files={"file": ("historical.csv", source.getvalue().encode())})
    assert imported.status_code == 200, imported.text
    historical_features = feature_csv(historical, "ssr", {
        "ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.4, "ssr_p4": 0.2, "ssr_p5": 0.1,
    }, source=imported.json()["sha256"])
    historical_features = historical_features.replace(b"test-v1", generated["feature_version"].encode())
    historical_features = historical_features.replace(b"synthetic-model", generated["model_id"].encode())
    trained = client.post("/api/business-models/train",
                          data={"import_sha256": imported.json()["sha256"], "split": "experiment"},
                          files={"feature_files": ("historical-ssr.csv", historical_features)})
    assert trained.status_code == 200, trained.text
    forecast = client.post("/api/business-forecasts",
                           data={"model_id": trained.json()["id"], "model_name": "logistic_plus_ssr"},
                           files=[("file", ("proposals.csv", proposals)),
                                  ("feature_files", ("simulated-ssr.csv", exported.content))])
    assert forecast.status_code == 200, forecast.text
    assert forecast.json()["forecast"]["ai_feature_batches"]["ssr"]["simulation_run_id"] == result["id"]
    forecast_id = forecast.json()["id"]
    assert client.get(f"/api/business-forecasts/{forecast_id}/files/features-ssr.csv").content == exported.content

    reconciliation = client.post(f"/api/business-forecasts/{forecast_id}/reconciliations",
                                 files={"file": ("outcomes.csv", outcomes)})
    assert reconciliation.status_code == 200, reconciliation.text
    assert reconciliation.json()["report"]["rows"] == 2
    assert reconciliation.json()["report"]["forecast_id"] == forecast.json()["forecast"]["forecast_id"]

    reconciliation_ids = [UUID(reconciliation.json()["id"])]
    for index in range(2, 9):
        next_outcomes = outcomes.replace(b"prospective-demo-001", f"prospective-demo-{index:03d}".encode())
        next_proposals = prediction_inputs_csv(parse_business_data(next_outcomes)["rows"])
        next_result = asyncio.run(run(_matching_experiment(), FakeClient()))
        storage.save(next_result)
        next_features = client.post(f"/api/experiments/{next_result['id']}/ssr-features",
                                    files={"file": ("proposals.csv", next_proposals)})
        assert next_features.status_code == 200, next_features.text
        next_forecast = client.post("/api/business-forecasts",
                                    data={"model_id": trained.json()["id"], "model_name": "logistic_plus_ssr"},
                                    files=[("file", ("proposals.csv", next_proposals)),
                                           ("feature_files", ("simulated-ssr.csv", next_features.content))])
        assert next_forecast.status_code == 200, next_forecast.text
        next_reconciliation = client.post(f"/api/business-forecasts/{next_forecast.json()['id']}/reconciliations",
                                          files={"file": ("outcomes.csv", next_outcomes)})
        assert next_reconciliation.status_code == 200, next_reconciliation.text
        reconciliation_ids.append(UUID(next_reconciliation.json()["id"]))

    assembled_path = tmp_path / "assembled"
    manifest = assemble(reconciliation_ids, assembled_path)
    assert verify(assembled_path) == manifest
    assert manifest["rows"] == 16
    assert len(manifest["sources"]) == 8
    assembled_data = (assembled_path / "business-data.json").read_bytes()
    assembled_features = (assembled_path / "features-ssr.csv").read_bytes()
    parsed = parse_business_data(assembled_data, "business-data.json")
    assert not parsed["problems"]
    assert len(parse_feature_batch(assembled_features, manifest["business_data_sha256"], parsed["rows"])["simulation_run_ids"]) == 8
    created_assembly = client.post("/api/business-assemblies", json=[str(item) for item in reconciliation_ids])
    assert created_assembly.status_code == 200, created_assembly.text
    assembly_id = created_assembly.json()["id"]
    assert created_assembly.json()["manifest"] == manifest
    assert created_assembly.json()["business_import"]["row_count"] == 16
    assert client.get(f"/api/business-assemblies/{assembly_id}").json()["manifest"] == manifest
    assert client.get(f"/api/business-assemblies/{assembly_id}/files/features-ssr.csv").content == assembled_features
    assert client.get(f"/api/business-assemblies/{assembly_id}/files/business-data.json").content == assembled_data
    assert len(client.get("/api/business-assemblies").json()) == 1
    assert client.post("/api/business-assemblies", json=[str(reconciliation_ids[0])] * 2).status_code == 422
    imported_sha = created_assembly.json()["business_import"]["sha256"]
    retrained = client.post("/api/business-models/train",
                            data={"import_sha256": imported_sha, "split": "experiment"},
                            files={"feature_files": ("features-ssr.csv", assembled_features)})
    assert retrained.status_code == 200, retrained.text
    assert len(retrained.json()["manifest"]["ai_feature_batches"]["ssr"]["simulation_run_ids"]) == 8
    api_feature_path = tmp_path / "business-assemblies" / assembly_id / "features-ssr.csv"
    api_feature_path.write_bytes(api_feature_path.read_bytes() + b"changed")
    assert client.get(f"/api/business-assemblies/{assembly_id}").status_code == 409
    api_feature_path.write_bytes(assembled_features)
    with pytest.raises(ValueError, match="不同"):
        assemble([reconciliation_ids[0], reconciliation_ids[0]], tmp_path / "duplicate")
    (assembled_path / "features-ssr.csv").write_bytes(assembled_features + b"changed")
    with pytest.raises(ValueError, match="不一致"):
        verify(assembled_path)
    (assembled_path / "features-ssr.csv").write_bytes(assembled_features)

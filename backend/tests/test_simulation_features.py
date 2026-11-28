import asyncio
import csv
import hashlib
from io import StringIO
from pathlib import Path

from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.business_features import parse_prospective_feature_batch
from marketbench.business_predict import parse_inputs
from marketbench.models import ExperimentInput
from marketbench.runner import run

from test_workflow import FakeClient, experiment


INPUT_PATH = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"


def _matching_experiment():
    payload = experiment().model_dump(by_alias=True)
    payload["product"].update(title="家用变频空调", description="1.5 匹一级能效", benefits="补贴资格以页面规则为准；免费送装")
    payload["variants"][0]["copy"] = "突出到手价"
    payload["variants"][1]["copy"] = "突出送装服务"
    payload["variants"][1]["offer"] = {"final_price": 3099, "benefits": "补贴资格以页面规则为准；免费送装"}
    return ExperimentInput.model_validate(payload)


def test_saved_simulation_exports_prospective_ssr_with_run_provenance(tmp_path, monkeypatch):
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

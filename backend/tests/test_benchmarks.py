import hashlib
import json
from uuid import uuid4

from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.benchmarks import REGISTRY


def test_shared_benchmark_registry_and_unknown_dataset():
    client = TestClient(app)
    rows = client.get("/api/benchmarks").json()
    assert {row["benchmark"] for row in rows} == {"ConversionBench", "CreativeBench", "UpliftBench", "IntentBench", "PersonaBench", "BehaviorBench"}
    assert all(row["measurement_unit"] and row["label_definition"] for row in rows)
    assert all(row["schema"] and row["split_version"] and row["preprocessing_version"] for row in rows)
    creative_ranking = next(row for row in rows if row["dataset_id"] == "alimama-creative-ranking")
    rees46 = next(row for row in rows if row["dataset_id"] == "rees46-electronics-events")
    completejourney = next(row for row in rows if row["dataset_id"] == "completejourney-coupon-recipients")
    assert rees46["benchmark"] == "ConversionBench"
    assert rees46["schema"]["format"] == "gzip CSV"
    assert completejourney["benchmark"] == "ConversionBench"
    assert completejourney["access_status"] == "multi_file_local"
    assert creative_ranking["access_status"] == "mirror_exploratory_evaluated"
    assert client.get("/api/benchmarks/creative-ranking").json()["evaluation_status"] == "mirror_exploratory_evaluated"
    assert client.get("/api/research/creative-ranking-vision").json()["sample_items"] == 30
    assert client.get("/api/research/twin-profile-shuffle").json()["test_answer_cells"] == 144
    assert client.get("/api/research/rees46-new-sku").json()["new_sku"]["rows"] == 10742
    assert client.get("/api/research/completejourney-coupon-baseline").json()["split"]["test_rows"] == 744
    assert client.get("/api/research/hillstrom-email-rct").json()["rows"] == 64000
    assert client.post("/api/benchmarks/creative-ranking", files={"file": ("sample.zip", b"unverified")}).status_code == 422
    assert client.post("/api/benchmarks/opera-behavior", files={"file": ("sample.zip", b"unverified")}).status_code == 422
    assert client.post("/api/benchmarks/rees46-electronics", files={"file": ("sample.gz", b"unverified")}).status_code == 422
    assert client.post("/api/benchmarks/completejourney", files={"file": ("sample.zip", b"unverified")}).status_code == 422
    assert client.get("/api/benchmarks/not-found").status_code == 404


def test_uploaded_benchmark_registry_tracks_file_size_and_sample_count(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "marketbench.sqlite3")
    monkeypatch.setitem(REGISTRY["uci"], "evaluate", lambda data: {"sha256": hashlib.sha256(data).hexdigest(), "rows": 2})
    content = b"a,b\n1,2\n"
    client = TestClient(app)
    legacy_report = {"sha256": "legacy-source", "rows": 1}
    legacy_path = tmp_path / REGISTRY["uci"]["report_filename"]
    legacy_path.write_text(json.dumps(legacy_report), encoding="utf-8")
    assert client.get("/api/benchmarks/uci").json() == legacy_report
    report = client.post("/api/benchmarks/uci", files={"file": ("sample.csv", content, "text/csv")})
    assert report.status_code == 200
    assert report.json()["file_size"] == len(content)
    first_id = report.json()["artifact_id"]
    first = client.get(f"/api/benchmark-runs/{first_id}")
    assert first.status_code == 200, first.text
    assert first.json()["manifest"]["source_sha256"] == hashlib.sha256(content).hexdigest()
    assert first.json()["manifest"]["split_version"] == REGISTRY["uci"]["split_version"]
    assert client.get(f"/api/benchmark-runs/{first_id}/files/source-original").content == content
    assert client.get(f"/api/benchmark-runs/{first_id}/files/no.csv").status_code == 404
    assert client.get(f"/api/benchmark-runs/{uuid4()}").status_code == 404
    registered = next(row for row in client.get("/api/benchmarks").json() if row["dataset_id"] == "uci-online-shoppers")
    assert registered["file_checksum"] == hashlib.sha256(content).hexdigest()
    assert registered["file_size"] == len(content)
    assert registered["sample_count"] == 2
    second_content = b"a,b\n3,4\n"
    second = client.post("/api/benchmarks/uci", files={"file": ("second.csv", second_content, "text/csv")})
    assert second.status_code == 200, second.text
    assert second.json()["artifact_id"] != first_id
    assert client.get("/api/benchmarks/uci").json()["artifact_id"] == second.json()["artifact_id"]
    assert client.get("/api/benchmarks/uci/legacy").json() == legacy_report
    assert json.loads(legacy_path.read_text(encoding="utf-8")) == legacy_report
    assert client.get(f"/api/benchmark-runs/{first_id}/files/source-original").content == content
    assert len(client.get("/api/benchmark-runs").json()) == 2

    pointer = tmp_path / "benchmark-runs" / "uci.latest"
    pointer.write_text(first_id, encoding="ascii")
    assert client.get("/api/benchmarks/uci").json()["artifact_id"] == first_id
    pointer.write_text("not-a-uuid", encoding="ascii")
    assert client.get("/api/benchmarks/uci").status_code == 409
    pointer.write_text(second.json()["artifact_id"], encoding="ascii")

    source_path = tmp_path / "benchmark-runs" / first_id / "source-original"
    source_path.write_bytes(b"changed")
    assert client.get(f"/api/benchmark-runs/{first_id}").status_code == 409
    source_path.write_bytes(content)
    assert client.get(f"/api/benchmark-runs/{first_id}").status_code == 200
    report_path = tmp_path / "benchmark-runs" / first_id / "evaluation.json"
    original_report = report_path.read_bytes()
    report_path.write_bytes(original_report + b"changed")
    assert client.get(f"/api/benchmark-runs/{first_id}").status_code == 409
    report_path.write_bytes(original_report)

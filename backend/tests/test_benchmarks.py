import hashlib

from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.benchmarks import REGISTRY


def test_shared_benchmark_registry_and_unknown_dataset():
    client = TestClient(app)
    rows = client.get("/api/benchmarks").json()
    assert {row["benchmark"] for row in rows} == {"ConversionBench", "CreativeBench", "UpliftBench", "IntentBench", "PersonaBench"}
    assert all(row["measurement_unit"] and row["label_definition"] for row in rows)
    assert all(row["schema"] and row["split_version"] and row["preprocessing_version"] for row in rows)
    creative_ranking = next(row for row in rows if row["dataset_id"] == "alimama-creative-ranking")
    assert creative_ranking["access_status"] == "mirror_exploratory_evaluated"
    assert client.get("/api/benchmarks/creative-ranking").json()["evaluation_status"] == "mirror_exploratory_evaluated"
    assert client.get("/api/research/creative-ranking-vision").json()["sample_items"] == 30
    assert client.get("/api/research/twin-profile-shuffle").json()["test_answer_cells"] == 144
    assert client.post("/api/benchmarks/creative-ranking", files={"file": ("sample.zip", b"unverified")}).status_code == 422
    assert client.get("/api/benchmarks/not-found").status_code == 404


def test_uploaded_benchmark_registry_tracks_file_size_and_sample_count(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "marketbench.sqlite3")
    monkeypatch.setitem(REGISTRY["uci"], "evaluate", lambda data: {"sha256": hashlib.sha256(data).hexdigest(), "rows": 2})
    content = b"a,b\n1,2\n"
    client = TestClient(app)
    report = client.post("/api/benchmarks/uci", files={"file": ("sample.csv", content, "text/csv")})
    assert report.status_code == 200
    assert report.json()["file_size"] == len(content)
    registered = next(row for row in client.get("/api/benchmarks").json() if row["dataset_id"] == "uci-online-shoppers")
    assert registered["file_checksum"] == hashlib.sha256(content).hexdigest()
    assert registered["file_size"] == len(content)
    assert registered["sample_count"] == 2

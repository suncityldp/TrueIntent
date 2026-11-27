from fastapi.testclient import TestClient

from marketbench.api import app


def test_shared_benchmark_registry_and_unknown_dataset():
    client = TestClient(app)
    rows = client.get("/api/benchmarks").json()
    assert {row["benchmark"] for row in rows} == {"ConversionBench", "CreativeBench", "UpliftBench", "IntentBench", "PersonaBench"}
    assert all(row["measurement_unit"] and row["label_definition"] for row in rows)
    assert client.get("/api/benchmarks/not-found").status_code == 404

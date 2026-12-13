import json
from itertools import product
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.review_budget import adjust, allocate

from scripts.evaluate_budget import replay

client = TestClient(app)


def test_optimal_with_caps_and_ties():
    curves = {"a": [0.2, 0.3, 0.95], "b": [0.5, 0.8, 0.9], "c": [0.95, 1]}
    for slots, target in product(range(3, 9), (0.5, 0.9, 1.0)):
        plan = allocate(curves, slots, target)

        def score(p, target=target):
            return sum(min(target, curves[key][k - 1]) for key, k in p.items())

        feasible = [
            dict(zip(curves, k, strict=True))
            for k in product(range(1, 4), range(1, 4), range(1, 3))
            if sum(k) <= slots
        ]
        best = max(feasible, key=lambda p: (score(p), -sum(p.values())))
        assert score(plan) == pytest.approx(score(best))
        assert sum(plan.values()) == sum(best.values())
        assert allocate(dict(reversed(curves.items())), slots, target) == plan
    for odds in (0.1, 1, 10):
        values = [adjust(k / 10, odds) for k in range(11)]
        assert values == sorted(values)
        assert values[0] == 0 and values[-1] == 1


@pytest.mark.parametrize("hours", [24, 72, 168])
def test_demo_and_allocation(hours):
    response = client.post("/api/review/analyze", data={"demo_hours": str(hours)})
    assert response.status_code == 200
    report = response.json()
    assert report["hours"] == hours and report["demo"]
    assert report["calibration"]["observations"] > 0
    curves = {g["name"]: [p["coverage"] for p in g["shortlist"]["picks"]] for g in report["groups"]}
    plan = client.post("/api/review/allocate", json={"curves": curves, "slots": 6, "target": 0.9})
    assert plan.status_code == 200 and sum(plan.json().values()) <= 6
    for row in ([0.5, 0.3], [0.2, 1.1], []):
        assert (
            client.post(
                "/api/review/allocate", json={"curves": {"bad": row}, "slots": 1, "target": 0.8}
            ).status_code
            == 422
        )


def test_import_is_separate_from_demo():
    history = "start,group,arm,clicked,paid,refunded\n" + "0,g,a,0,,\n0,g,b,0,1,\n" * 30
    current = "start,as_of,group,arm,clicks,paid_clicks,refunded_clicks\n1728000,1987200,g,a,50,5,1\n1728000,1987200,g,b,41,3,2\n"
    files = {"history": ("history.csv", history), "snapshot": ("snapshot.csv", current)}
    path = "/api/review/analyze"
    result = client.post(path, files=files).json()
    assert result["demo"] is False
    assert result["calibration"]["observations"] == 0
    assert result["groups"][0]["shortlist"]["picks"][-1]["coverage"] == 1
    assert client.post(path, files=files, data={"demo_hours": "72"}).status_code == 422
    assert client.post(path).status_code == 422
    for text in (
        "bad",
        history + "0,",
        history.replace("0,g,b", "0,g,a"),
        history.replace("0,g", "1728000,g"),
    ):
        assert client.post(path, files={**files, "history": ("bad.csv", text)}).status_code == 422


@pytest.mark.slow
def test_budget_replay():
    root = Path(__file__).resolve().parents[2]
    directory = root / "data/cascade"
    if not all(
        (directory / name).exists() for name in json.loads((root / "reports/budget-hashes.json").read_text())
    ):
        pytest.skip("Budget slices not downloaded")
    results = replay(directory)
    expected = json.loads((root / "reports/budget-results.json").read_text())
    for label in ("primary", "replication"):
        for h in ("24", "72", "168"):
            row = results[label][h]
            assert row["groups"] <= row["slots"] <= 2 * row["groups"]
            assert row["adaptive_gap_pp"] == pytest.approx(expected[label][h]["adaptive_gap_pp"])
            assert row["calibrated_brier"] == pytest.approx(expected[label][h]["calibrated_brier"])

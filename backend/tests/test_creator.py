import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.creator import DAY, HEADER, Tail, analyze, compare

from scripts.evaluate_creator import headlines, sparse

client = TestClient(app)
root = Path(__file__).resolve().parents[2]


def test_goals_and_funnel():
    a = {"impressions": 30000, "clicks": 2400, "completed": 1520}
    b = {"impressions": 30000, "clicks": 3150, "completed": 1160}

    def post(metric):
        return client.post(
            "/api/review/creator/compare", json={"a": a, "b": b, "metric": metric}
        )

    assert post("clicks").json()["pick"] == "B"
    result = post("completed").json()
    assert result["pick"] == "A" and result["opposite"] == ["completed"]
    assert result["metrics"]["completed"]["delta"] == pytest.approx(-0.012)
    assert post("follows").status_code == 422
    b["completed"] = None
    assert post("clicks").status_code == 422
    b["completed"] = 3151
    assert post("completed").status_code == 422
    b["completed"] = False
    assert post("completed").status_code == 422


def test_swap_invariance():
    for a in range(21):
        for b in range(21):
            x = compare(a, 20, b, 20)
            y = compare(b, 20, a, 20)
            assert x["interval"] == pytest.approx([-v for v in reversed(y["interval"])])
            assert x["pick"] == {"A": "B", "B": "A", None: None}[y["pick"]]
            if a == b:
                assert x["pick"] is None


def test_sparse_outlier():
    hist = Tail()
    for _ in range(18):
        hist.add(100, 0)
    assert hist.predict(100) is None
    hist.add(100, 190)
    assert hist.predict(100) == {"pooled": 10, "typical": 0, "bounds": [0, 190]}


def row(i, final="", site="B站", account="模拟", kind="视频", early=100):
    return f"{site},{account},{kind},{i},标题,{1700000000 + i * DAY},{early},{final},"


def test_maturity_order_and_isolation():
    history = [row(i, 150 + i) for i in range(19)]
    target = row(25)

    def project(lines, days=7):
        groups = analyze("\n".join([HEADER, *lines]), days, 160)
        return next(
            g["pending"][0]
            for g in groups
            if g["platform"] == "B站"
            and g["format"] == "视频"
            and g["account"] == "模拟"
        )

    expected = project([*history, target])
    assert expected["history"] == 19 and expected["pick"] is None
    assert expected["bounds"] == [150, 168]
    changes = [
        row(19, 99999),
        row(28, 99999),
        row(2, 99999, site="抖音"),
        row(2, 99999, account="另一个"),
        row(22, 99999, kind="短视频"),
    ]
    assert project([target, *changes, *reversed(history)]) == expected
    assert project([*history, target], 30)["history"] == 0
    assert project([*history, row(24)])["typical"] is None
    assert project([row(24, early=200)])["reached"]


@pytest.mark.parametrize(
    "bad",
    [[row(1), row(1)], [row(2, 99)], [row(3, -2)], [row(4, 101) + "100"], ["wrong"]],
)
def test_invalid_file(bad):
    with pytest.raises(ValueError):
        analyze("\n".join([HEADER, *bad]), 7, 100)


@pytest.mark.parametrize("days", [7, 30])
def test_demo_upload(days):
    raw = (root / "frontend/public/creator-demo.csv").read_bytes()
    response = client.post(
        "/api/review/creator/forecast",
        data={"days": days, "target": 10000},
        files={"file": ("a.csv", raw)},
    )
    assert response.status_code == 200
    group = response.json()[0]
    t = group["backtest"]
    assert 0 <= t["correct"] <= t["decided"] <= t["n"] - t["reached"]
    assert len(group["pending"]) == (3 if days == 7 else 7)


@pytest.mark.slow
@pytest.mark.parametrize(
    "source,filename,run",
    [
        ("upworthy", "upworthy/confirmatory.csv", headlines),
        ("rees46", "rees46/electronics-events.csv.gz", sparse),
    ],
)
def test_creator_replay(source, filename, run):
    path = root / "data" / filename
    if not path.exists():
        pytest.skip("public dataset not downloaded")
    expected = json.loads((root / "reports/creator-replay.json").read_text())[source]
    assert run(path) == expected

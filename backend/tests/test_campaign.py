import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.campaign import Campaign, Settlement, freeze, settle

from scripts.evaluate_campaign import replay

root = Path(__file__).resolve().parents[2]
client = TestClient(app)


@pytest.fixture
def sample():
    return [
        json.loads(
            (root / f"frontend/public/{key}-demo.json").read_text(encoding="utf-8")
        )
        for key in ("campaign", "settlement")
    ]


def test_end_to_end(sample):
    data, actual = sample
    first = client.post("/api/review/freeze", json=data)
    assert first.status_code == 200
    lock = first.json()
    assert lock["pick"] == "B" and lock["baseline"] == "A"
    a, b = lock["versions"].values()
    assert b["findings"] == []
    assert {f["code"] for f in a["findings"]} == {
        "price_understatement_risk",
        "hidden_mandatory_condition",
        "service_fee_conflict",
    }
    assert any("100 元/台" in f["suggested_fix"] for f in a["findings"])
    # A has 1.64 retained purchases, 0.41 returns and 2.05 installations.
    assert a["yuan_per_1000"] == pytest.approx(
        (1.64 * 299 - 2.05 * 180 - 0.41 * 120) * 1000 / 3
    )
    result = client.post(
        "/api/review/settle",
        json={"campaign": data, "saved": lock, "settlement": actual},
    )
    assert result.status_code == 200
    outcome = result.json()
    assert outcome["observed"]["A"]["rates"]["complaint"] == 1 / 3
    assert outcome["gain"] == pytest.approx((369 / 2 + 181 / 3) * 1000)
    assert outcome["regret"] == 0
    data["offers"]["B"]["unit_fen"]["installation"] += 1
    assert (
        client.post(
            "/api/review/settle",
            json={"campaign": data, "saved": lock, "settlement": actual},
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "path,value",
    [
        ("development_ids", ["demo-install"]),
        ("history.0.experiment_id", "demo-install"),
        ("history.1.through", "2026-05-01"),
        ("history.0.refunded", 99),
        ("history.1.retained", 30),
        ("states.1.material_version", "B"),
        ("states.1.paid_day", 2),
        ("as_of", "2026-05-04"),
        ("offers.A.unit_fen.subsidy", None),
        ("offers.A.unit_fen.reverse", True),
        ("states", {}),
    ],
)
def test_invalid_snapshot(sample, path, value):
    item = sample[0]
    *keys, last = path.split(".")
    for key in keys:
        item = item[int(key) if isinstance(item, list) else key]
    item[last] = value
    assert client.post("/api/review/freeze", json=sample[0]).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"paid_day": 4},
        {"refunded_day": 1},
        {"refunded_day": 15},
        {"refund": 1},
        {"refund": None},
        {"reverse": -1},
    ],
)
def test_invalid_settlement(sample, change):
    data, actual = sample
    actual["accounts"]["2"].update(change)
    lock = freeze(Campaign.model_validate(data))
    assert (
        client.post(
            "/api/review/settle",
            json={"campaign": data, "saved": lock, "settlement": actual},
        ).status_code
        == 422
    )


def test_no_selection_on_partial_settlement(sample):
    data, actual = sample
    data = Campaign.model_validate(data)
    lock = freeze(data)
    del actual["accounts"]["4"]
    with pytest.raises(ValueError, match="名单"):
        settle(data, lock, Settlement.model_validate(actual))


def test_cost_monotonicity_and_regret(sample):
    data, actual = sample
    data = Campaign.model_validate(data)
    actual = Settlement.model_validate(actual)
    previous = float("inf")
    for cost in (0, 5000, 20000, 100000):
        data.offers["B"].unit_fen.installation = cost
        lock = freeze(data)
        b = lock["versions"]["B"]
        assert b["yuan_per_1000"] < previous
        previous = b["yuan_per_1000"]
        result = settle(data, lock, actual)
        assert min(result["regret"], result["baseline_regret"]) >= 0
        assert result["gain"] == result["baseline_regret"] - result["regret"]
    assert lock["pick"] == "A"


@pytest.mark.slow
def test_public_price_replay():
    path = root / "data/rees46/electronics-events.csv.gz"
    if not path.exists():
        pytest.skip("REES46 unavailable")
    assert replay(path) == pytest.approx(
        json.loads((root / "reports/campaign-proxy.json").read_text())
    )


def test_modified_pick_is_rejected(sample):
    data, actual = sample
    data = Campaign.model_validate(data)
    lock = freeze(data)
    lock["pick"] = "A"
    with pytest.raises(ValueError, match="摘要"):
        settle(data, lock, Settlement.model_validate(actual))


def test_refunded_state_and_tie(sample):
    data, _ = sample
    for v in data["states"].values():
        v["state"] = "refunded"
    lock = freeze(Campaign.model_validate(data))
    assert lock["pick"] == lock["baseline"] == "A"
    assert lock["versions"]["B"]["yuan_per_1000"] == -300000

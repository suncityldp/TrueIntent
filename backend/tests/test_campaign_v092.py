"""Regression IDs from the 0.9.2 specification. All receipts here are synthetic."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.campaign import Campaign, Settlement, freeze, settle

from scripts.campaign_v092_demo import fixtures

client = TestClient(app)
public = Path(__file__).resolve().parents[2] / "frontend/public"


def request(method, payload, status=200):
    result = client.post("/api/review/" + method, json=payload)
    assert result.status_code == status, result.text
    return result.json()


def demo(key):
    return json.loads((public / f"{key}-demo.json").read_text("utf8"))


def test_I01_I02_I03_J01_v1_baseline():
    data = demo("campaign")
    snap = Campaign.model_validate(data)
    locked = freeze(snap)
    raw = demo("settlement")
    assert settle(snap, locked, Settlement.model_validate(raw))["regret"] == 0
    raw["accounts"]["2"]["refund"] = 10000
    with pytest.raises(ValueError, match="全额退款"):
        settle(snap, locked, Settlement.model_validate(raw))
    assert (
        locked["pick"] == "B"
        and locked["baseline"] == "A"
        and "release_pick" not in locked
    )
    assert round(locked["versions"]["A"]["yuan_per_1000"], 2) == 24053.33
    a, b = snap.offers.values()
    a.material, b.material = b.material, a.material
    swapped = freeze(snap)
    assert swapped["pick"] == "B" and swapped["versions"]["B"]["findings"]
    a.unit_fen.subsidy = 5000
    assert freeze(snap)["pick"] == "A"


def test_I01_I02_I03_economic_and_release_are_separate():
    data, _ = fixtures()
    a, b = data["offers"].values()
    for subsidy, winner, value in [(30000, "B", 24053.33), (5000, "A", 160720.0)]:
        a["unit_fen"]["subsidy"] = subsidy
        lock = request("freeze", data)
        assert lock["economic_pick"] == lock["pick"] == winner
        assert lock["baseline"] == "A"
        assert lock["publication_status_by_variant"] == {
            "A": "blocked",
            "B": "eligible_for_test",
        }
        assert (
            lock["release_pick"] == "B"
            and lock["synthetic"]
            and not lock["publish_enabled"]
        )
        assert round(lock["versions"]["A"]["yuan_per_1000"], 2) == value
        assert lock["versions"]["B"]["yuan_per_1000"] == 123480.0
        assert lock["versions"]["A"]["expected_retained"] == 1.64
    a["unit_fen"]["subsidy"] = 30000
    a["material"], b["material"] = b["material"], a["material"]
    lock = request("freeze", data)
    assert lock["economic_pick"] == "B" and lock["release_pick"] == "A"
    assert lock["publication_status_by_variant"]["B"] == "blocked"
    assert round(lock["versions"]["A"]["yuan_per_1000"], 2) == 24053.33
    assert lock["versions"]["B"]["yuan_per_1000"] == 123480


def test_J01_partial_refund():
    data, actual = fixtures()
    lock = request("freeze", data)
    report = request("settle", {"campaign": data, "saved": lock, "settlement": actual})
    unit = report["accounts"]["2"]
    assert unit["payment_fen"] == 329900 and unit["customer_net_fen"] == 319900
    assert unit["retained_users"] == unit["paid_users"] == 1
    assert unit["fully_refunded_or_cancelled_users"] == 0


def report(data, actual, status=200, saved=None):
    return request(
        "settle",
        {
            "campaign": data,
            "saved": saved or request("freeze", data),
            "settlement": actual,
        },
        status,
    )


def event(actual, name):
    return next(r for r in actual["events"] if r["event_id"] == name)


def test_I04_sensitivity():
    data, _ = fixtures()
    a, b = data["offers"].values()
    a["material"] = deepcopy(b["material"])
    for subsidy, winner, value in [(11812, "A", 123481.07), (11813, "B", 123475.60)]:
        a["unit_fen"]["subsidy"] = subsidy
        locked = request("freeze", data)
        assert round(locked["versions"]["A"]["yuan_per_1000"], 2) == value
        assert locked["economic_pick"] == locked["release_pick"] == winner
        assert 11812 < locked["sensitivity"]["A"]["break_even_subsidy_fen"] < 11813
        assert [p["subsidy_fen"] for p in locked["sensitivity"]["A"]["scenarios"]] == [
            subsidy - 1,
            subsidy,
            subsidy + 1,
        ]
    a["subsidy_range_fen"] = [11812, 11813]
    locked = request("freeze", data)
    assert (
        locked["release_pick"] is None
        and locked["decision_reasons"]["selection"] == "sensitive_to_subsidy"
    )


def test_I05_status_and_revisions():
    data, _ = fixtures()
    a, b = data["offers"].values()
    good = b["material"]
    b["material"] = deepcopy(a["material"])
    blocked = request("freeze", data)
    assert set(blocked["publication_status_by_variant"].values()) == {"blocked"}
    assert blocked["release_pick"] is None
    data.update(evidence_revision=2, parent_sha256=blocked["sha256"])
    a["material"] = b["material"] = good
    improved = request("freeze", data)
    assert set(improved["publication_status_by_variant"].values()) == {
        "eligible_for_test"
    }
    assert request("freeze", blocked["snapshot"]) == blocked
    b["visual_review_pending"] = True
    assert (
        request("freeze", data)["publication_status_by_variant"]["B"]
        == "review_required"
    )
    b["visual_review_pending"] = False
    a["unit_fen"]["installation"] = None
    unknown = request("freeze", data)
    assert unknown["release_pick"] is None and unknown["economic_pick"] is None
    assert unknown["versions"]["A"]["yuan_per_1000"] is None
    a["unit_fen"]["installation"] = 18000
    for row in data["states"].values():
        row["state"] = "refunded"
    tie = request("freeze", data)
    assert tie["economic_status"] == "tie" and tie["pick"] == "A"
    assert tie["economic_pick"] is tie["release_pick"] is None
    a["evidence"] = b["evidence"] = []
    data["synthetic"] = False
    pending = request("freeze", data)
    assert set(pending["publication_status_by_variant"].values()) == {"review_required"}
    assert pending["release_pick"] is None


def test_I05_reject_unverified_real_path():
    from trueintent.installation_audit import Roster

    data, _ = fixtures()
    data["synthetic"] = False
    data["roster"]["plan"]["experiment_id"] = "without-proof"
    data["roster"]["eligible"] = [
        {"unit_id": str(i), "assigned_on": "2026-05-01"} for i in range(1, 21)
    ]
    data["states"] = {
        r.unit_id: {"state": "unpaid", "material_version": r.material_version}
        for r in Roster.model_validate(data["roster"]).allocate()
    }
    for offer in data["offers"].values():
        offer["evidence"][0]["source_kind"] = "local_ocr"
    lock = request("freeze", data)
    assert not lock["synthetic"] and lock["release_pick"] is None
    assert set(lock["publication_status_by_variant"].values()) == {"review_required"}


@pytest.mark.parametrize(
    "change",
    ["cost", "ledger", "scope", "receipt", "no_roster", "empty_group", "future"],
)
def test_I06_integrity(change):
    data, actual = fixtures()
    original = deepcopy(data)
    lock = request("freeze", data)
    a = data["offers"]["A"]
    if change == "cost":
        a["unit_fen"]["installation"] += 1
    if change == "ledger":
        a["ledger"]["true_net_price"] += 1
    if change == "scope":
        a["scope"]["region"] = "上海"
    if change == "receipt":
        a["evidence"][0]["source_ref"] = "another"
    if change == "no_roster":
        del data["roster"]
    if change == "empty_group":
        data["roster"]["eligible"] = data["roster"]["eligible"][:2]
        data["states"] = {k: data["states"][k] for k in ("1", "2")}
    if change == "future":
        a["evidence"][0]["observed_at"] = "2026-05-04T00:00:00+08:00"
    report(data, actual, 422, lock)
    assert request("freeze", original) == lock


def test_J02_price_protection():
    data, actual = fixtures()
    actual["events"].remove(event(actual, "3-subsidy_reversal"))
    covered = report(data, actual)["accounts"]["3"]
    actual["events"].remove(event(actual, "3-subsidy_received"))
    paid = report(data, actual)["accounts"]["3"]
    assert paid["customer_net_fen"] == covered["customer_net_fen"] == 319900
    assert paid["merchant_received_fen"] == 319900
    assert covered["merchant_received_fen"] == 329900
    assert paid["retained_users"] == covered["retained_users"] == 1


def full_refund(actual):
    full = dict(
        event(actual, "2-partial_refund"),
        event_id="full",
        amount_fen=319900,
        kind="full_refund",
        source_ref="full",
        occurred_at="2026-05-06T14:00:00+08:00",
        recorded_at="2026-05-06T14:00:00+08:00",
    )
    actual["accounts"]["2"]["retention_state"] = "returned"
    actual["events"].append(full)
    return full


def test_J03_reimport_and_overpayment():
    data, actual = fixtures()
    full = full_refund(actual)
    locked = request("freeze", data)
    expected = report(data, actual, saved=locked)
    unit = expected["accounts"]["2"]
    assert unit["refund_fen"] == 329900 and unit["customer_net_fen"] == 0
    assert (
        unit["any_refund_users"]
        == unit["refund_order_count"]
        == unit["fully_refunded_or_cancelled_users"]
        == 1
    )
    assert unit["retained_users"] == 0 and unit["installation_fen"] == 18000
    actual["events"].append(dict(full))
    actual["events"].reverse()
    assert report(data, actual, saved=locked) == expected
    actual["events"][0]["amount_fen"] += 1
    report(data, actual, 422, locked)
    actual["events"].pop(0)
    full["amount_fen"] += 1
    report(data, actual, 422, locked)


def test_J04_contribution():
    data, actual = fixtures()

    def posting(kind, amount):
        event(actual, "3-" + kind)["amount_fen"] = amount

    posting("payment", 306000)
    posting("subsidy_received", 54000)
    posting("merchant_subsidy", 0)
    actual["events"].remove(event(actual, "3-price_protection"))
    actual["events"].append(
        dict(
            event(actual, "3-installation"),
            event_id="comp",
            kind="compensation",
            amount_fen=2000,
            payee="buyer",
            source_ref="comp",
        )
    )
    account = report(data, actual)["accounts"]["3"]
    assert account["contribution_fen"] == 66000
    posting("subsidy_reversal", 54001)
    report(data, actual, 422)
    posting("subsidy_reversal", 4000)
    actual["events"].remove(event(actual, "3-goods_cost"))
    incomplete = report(data, actual)
    assert incomplete["accounts"]["3"]["missing_costs"] == ["goods_cost"]
    assert (
        incomplete["observed"]["B"]["contribution_fen"] is None
        and incomplete["gain"] is None
    )


def test_J05_and_J08_mixed_and_known_aggregates():
    from trueintent.business_reconcile import observed_funnel_metrics
    from trueintent.journey_business import Outcome, reconcile

    binding = json.loads(
        (public.parents[1] / "examples/journey-v090/features.json").read_text("utf8")
    )[0]
    base = {
        "id": binding["id"],
        "snapshot_id": binding["snapshot_id"],
        "binding_id": binding["binding_id"],
        "variant_id": "A",
        "observed_at": "2090-01-01T00:00:00Z",
        "assigned_users": 100,
        "unique_visitors": 80,
        "paid_users": 10,
        "any_refund_users": 3,
        "payment_fen": 306000,
        "subsidy_received_fen": 54000,
        "subsidy_reversal_fen": 4000,
        "compensation_fen": 2000,
        "refund_fen": 10000,
        "price_protection_fen": 0,
        "total_cost_fen": 278000,
    }
    mixed = reconcile([binding], [base])["rows"][0]
    assert mixed["net_rate"] is mixed["retained_per_assigned"] is None
    assert mixed["retention_warning"] and mixed["refund_users"] == 3
    confirmed = dict(base, fully_refunded_or_cancelled_users=1, retained_users=9)
    row = reconcile([binding], [confirmed])["rows"][0]
    assert row["net_rate"] == row["retained_per_assigned"] == 0.09
    assert row["contribution_per_100"] == row["contribution_per_100_assigned"] == 660
    assert row["contribution_per_100_visitors"] == 825
    observed = observed_funnel_metrics(
        [
            dict(
                binding["plan"],
                **confirmed,
                exposure_count=None,
                data_source="user_provided",
            )
        ]
    )["rows"][0]
    assert observed["observed_net_paid_per_assigned_user"] == 0.09
    assert observed["observed_refund_or_cancel_rate"] is None
    assert observed["observed_contribution_profit"] == "660"
    with pytest.raises(ValueError):
        Outcome.model_validate(dict(confirmed, retained_users=10))


def test_J05_J08_one_hundred_assignments():
    from trueintent.installation_audit import Roster

    data, actual = fixtures()
    data["roster"]["eligible"] = [
        {"unit_id": str(i), "assigned_on": "2026-05-01"} for i in range(1, 101)
    ]
    data["states"] = {}
    actual["accounts"] = {}
    events = []
    for assignee in Roster.model_validate(data["roster"]).allocate():
        key = assignee.unit_id
        n = int(key)
        data["states"][key] = {
            "state": "open" if n <= 10 else "unpaid",
            "material_version": assignee.material_version,
        }
        state = "retained" if n <= 10 else "unpaid"
        if n <= 10:
            for kind, pay in (
                ("payment", 10000),
                ("merchant_subsidy", 0),
                ("goods_cost", 2200),
                ("installation", 0),
                ("reverse_logistics", 0),
            ):
                events.append(
                    dict(
                        event(actual, "1-" + kind),
                        unit_id=key,
                        order_id="o" + key,
                        event_id=key + kind,
                        amount_fen=pay,
                        source_ref=key + kind,
                    )
                )
        if n <= 3:
            state = "returned" if n == 3 else "retained"
            events.append(
                dict(
                    event(actual, "2-partial_refund"),
                    unit_id=key,
                    order_id="o" + key,
                    event_id=key + "r",
                    kind="full_refund" if n == 3 else "partial_refund",
                    source_ref=key + "r",
                    amount_fen=10000 if n == 3 else 1000,
                )
            )
        actual["accounts"][key] = {"retention_state": state}
    actual["events"] = events
    rows = report(data, actual)["observed"].values()
    assert (
        sum(r["retained_users"] for r in rows) == 9
        and sum(r["any_refund_users"] for r in rows) == 3
    )
    assert (
        sum(r["assigned"] for r in rows) == 100
        and sum(r["paid_users"] for r in rows) == 10
    )
    assert sum(r["yuan_per_1000"] * r["assigned"] for r in rows) / 100 == pytest.approx(
        6600
    )


def test_J06_event_windows():
    data, actual = fixtures()
    part = event(actual, "2-partial_refund")
    part.update(
        occurred_at="2026-05-03T08:00:00+08:00", recorded_at="2026-05-03T08:00:00+08:00"
    )
    data["states"]["2"]["partial_refund_fen"] = 10000
    lock = request("freeze", data)
    full_refund(actual)
    prior = report(data, actual, saved=lock)
    actual["events"].append(
        dict(
            part,
            event_id="late",
            kind="compensation",
            source_ref="later",
            occurred_at="2026-05-15T00:00:00+08:00",
            recorded_at="2026-05-15T00:00:00+08:00",
        )
    )
    settled = report(data, actual, saved=lock)
    assert settled["accounts"]["2"]["d3"]["state"] == "open"
    assert settled["accounts"]["2"]["d3"]["partial_refund_fen"] == 10000
    assert settled["accounts"]["2"]["fully_refunded_or_cancelled_users"] == 1
    assert [e["event_id"] for e in settled["adjustments"]] == ["late"]
    assert settled["settlement_sha256"] == prior[
        "settlement_sha256"
    ] and lock == request("freeze", data)
    part["recorded_at"] = "2026-05-04T00:00:00+08:00"
    report(data, actual, 422, lock)


@pytest.mark.parametrize(
    "fault",
    [
        "negative",
        "boolean",
        "early",
        "missing",
        "window",
        "tamper",
        "second",
        "allocation",
        "wrong_line",
        "unpaid",
        "direction",
        "unlinked",
    ],
)
def test_J07_event_validation(fault):
    data, actual = fixtures()
    lock = request("freeze", data)
    partial = event(actual, "2-partial_refund")
    if fault == "negative":
        partial["amount_fen"] = -1
    if fault == "boolean":
        partial["amount_fen"] = True
    if fault == "early":
        partial["occurred_at"] = "2026-05-01T12:00:00+08:00"
    if fault == "missing":
        del actual["accounts"]["4"]
    if fault == "window":
        actual["through"] = "2026-05-13"
    if fault == "tamper":
        lock["release_pick"] = "A"
    if fault == "second":
        actual["events"].append(dict(event(actual, "2-payment"), event_id="2b"))
    if fault == "allocation":
        partial["allocations_fen"] = {"L1": 9999}
    if fault == "wrong_line":
        partial["allocations_fen"] = {"L2": 10000}
    if fault == "unpaid":
        actual["events"].remove(event(actual, "2-payment"))
    if fault == "direction":
        partial["payer"] = "platform"
    if fault == "unlinked":
        event(actual, "3-subsidy_reversal")["reverses_event_id"] = None
    report(data, actual, 422, lock)
    assert report(*fixtures())["accounts"]["2"]["customer_net_fen"] == 319900


def test_E2E_5_freeze_settle_replay_mcp_cli(tmp_path):
    import asyncio
    import subprocess
    import sys

    from trueintent import review_tools

    data, actual = fixtures()
    for name, obj in [("campaign", data), ("settlement", actual)]:
        assert json.loads((public / f"{name}-v2.json").read_text("utf8")) == obj
    data["offers"]["A"]["unit_fen"]["subsidy"] = 5000
    locked = request("freeze", data)
    assert locked["economic_pick"] == "A" and locked["release_pick"] == "B"
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(json.dumps(data), "utf8")
    params = {"campaign_path": str(snapshot)}
    assert (
        asyncio.run(review_tools.call("trueintent_campaign_freeze", params)) == locked
    )
    expected = report(data, actual, saved=locked)
    path = str(public / "settlement-v2.json")
    assert (
        asyncio.run(
            review_tools.call(
                "trueintent_campaign_settle",
                dict(**params, settlement_path=path, saved=locked),
            )
        )
        == expected
    )
    cli = [
        sys.executable,
        "-m",
        "trueintent.campaign",
        str(snapshot),
        str(tmp_path / "lock.json"),
    ]
    subprocess.run(cli, check=True)
    original = (tmp_path / "lock.json").read_bytes()
    assert json.loads(original) == locked
    assert json.loads(subprocess.check_output(cli + ["--settlement", path])) == expected
    assert (tmp_path / "lock.json").read_bytes() == original
    assert expected["accounts"]["2"]["refund_fen"] == 10000
    assert expected["accounts"]["3"]["price_protection_fen"] == 10000
    assert expected["accounts"]["3"]["subsidy_reversal_fen"] == 4000


def test_I05_scenarios_and_untrusted_price():
    data, _ = fixtures()
    another = deepcopy(data["offers"])
    another["B"]["eligibility_known"] = False
    data["qualification_scenarios"] = {"other": another}
    locked = request("freeze", data)
    assert locked["release_pick"] is None
    assert locked["decision_reasons"]["selection"] == "inconsistent_scenarios"
    assert (
        locked["scenario_reports"]["other"]["publication_status_by_variant"]["B"]
        == "review_required"
    )
    assert locked["publication_status_by_variant"]["B"] == "eligible_for_test"
    another["A"]["material"] = {"display_title": "not the same material"}
    request("freeze", data, 422)
    del data["qualification_scenarios"]
    for invalid in [True, -1, "100.001", "NaN"]:
        data["offers"]["A"]["ledger"]["true_net_price"] = invalid
        request("freeze", data, 422)


def test_J07_multiline_allocation_and_single_payment():
    data, actual = fixtures()
    event(actual, "2-payment")["allocations_fen"] = {"L1": 329899, "L2": 1}
    event(actual, "2-partial_refund")["allocations_fen"] = {"L1": 9999, "L2": 1}
    result = report(data, actual)
    assert result["accounts"]["2"]["customer_net_fen"] == 319900
    event(actual, "2-partial_refund")["allocations_fen"] = {"L1": 9998, "L2": 2}
    report(data, actual, 422)

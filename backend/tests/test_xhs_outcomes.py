"""Fixed-window note outcomes must not silently become video or retrospective trials."""

import csv
from io import StringIO
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from trueintent import creator_ledger, storage
from trueintent import xhs_outcomes as ledger
from trueintent.api import app
from trueintent.creator import DAY

client = TestClient(app)
BASE = "/api/review/creator/xhs/outcomes"
START = 1800000000
A = {
    "title": "周末陶艺课",
    "cover_text": "双人336元",
    "body": "每人168元，两人336元。",
    "asset_hashes": ["a" * 64, "b" * 64],
}
B = {**A, "title": "陶艺课当天能带走吗"}
PLAN = {
    "account": "店铺A",
    "audience": "周末出游",
    "goal": "consult",
    "entry": "search",
    "mode": "random",
    "traffic": "organic",
    "unit": "people",
    "denominator": "assigned",
    "definition": "去重询问余位人数",
    "window_days": 7,
    "factor": "title",
    "prediction": "A",
    "min_per_arm": 100,
    "min_gain_pp": 1,
    "reason": "先讲价格",
    "confirmed": True,
    "randomized": True,
    "a": A,
    "b": B,
}
NATURAL = {"mode": "observation", "denominator": "readers", "randomized": False}
SINGLE = {**NATURAL, "b": None, "prediction": None, "factor": "bundle"}


@pytest.fixture(autouse=True)
def now(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "isolated.sqlite")
    clock = SimpleNamespace(now=START)
    monkeypatch.setattr(ledger, "time", SimpleNamespace(time=lambda: clock.now))
    return clock


def lock(expect=200, **kwargs):
    response = client.post(BASE + "/lock", json={**PLAN, **kwargs})
    assert response.status_code == expect, response.text
    return response.json()


def entry(item, **patch):
    start = item["locked_at"] + 1
    record = {
        "id": item["id"],
        "source": "内部核对表",
        "post_id": "P-07",
        "published_at": start,
        "window_end": start + item["plan"]["window_days"] * DAY,
        "a": {"base": 1000, "actions": 100},
        "b": {"base": 1000, "actions": 200} if item["plan"]["b"] else None,
        "complete": True,
        "disjoint": True,
    }
    return {**record, **patch}


def record(item, expect=200, **patch):
    response = client.post(BASE + "/record", json=entry(item, **patch))
    assert response.status_code == expect, response.text
    return response.json()


def dashboard():
    response = client.get(BASE + "/dashboard")
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    return response.json()


def test_lock_seals_only_summary_and_does_not_mutate_video_ledger():
    initial = tuple(creator_ledger.HEADER)
    assert dashboard() == {"items": [], "groups": []}
    item = lock()
    assert item == lock()
    assert len(item["digest"]) == 64 and item["prior"] is None
    assert item["plan"]["a"]["hash"] != item["plan"]["b"]["hash"]
    with storage.connect() as db:
        raw = db.execute("SELECT frozen FROM xhs_outcomes_v1").fetchone()[0]
        assert A["body"] not in raw and A["cover_text"] not in raw
        assert db.execute("SELECT count(*) FROM creator_trials").fetchone() == (0,)
    assert tuple(creator_ledger.HEADER) == initial


@pytest.mark.parametrize(
    "bad",
    [
        {"goal": "general"},
        {"goal": "search"},
        {"confirmed": False},
        {"confirmed": 1},
        {"randomized": False},
        {"denominator": "readers"},
        {"unit": "events"},
        {"window_days": 0},
        {"factor": "bundle"},
        {"min_gain_pp": -1},
        {"b": A},
        {"b": None},
        {"b": {**B, "body": "同时改正文"}},
        {"factor": "cover"},
        {"b": {**B, "asset_hashes": ["a" * 64, "c" * 64]}},
        {"a": {**A, "asset_hashes": ["oops"]}},
        {**NATURAL, "goal": "open"},
        {**NATURAL, "goal": "awareness"},
        {**NATURAL, "randomized": True},
        {**SINGLE, "prediction": "A"},
        {**SINGLE, "factor": "title"},
        {"account": " "},
    ],
)
def test_lock_rejects_invalid_design_or_unknown_target(bad):
    lock(422, **bad)
    assert not dashboard()["items"]


@pytest.mark.parametrize(
    ("factor", "hashes"),
    [("cover", ["c" * 64, "b" * 64]), ("body", ["a" * 64, "c" * 64])],
)
def test_picture_order_and_cover_are_part_of_factor(factor, hashes):
    lock(factor=factor, b={**A, "asset_hashes": hashes})


def test_retroactive_or_event_aggregate_is_observation_only():
    item = lock(**NATURAL, unit="events")
    answer = record(
        item,
        published_at=START - 7 * DAY,
        window_end=START,
        a={"base": 100, "actions": 140},
        b={"base": 100, "actions": 1000},
    )["outcome"]
    assert answer["status"] == "observation" and answer["winner"] is None
    assert answer["primary"] == {
        "rate_a": 1400,
        "rate_b": 10000,
        "delta": 8600,
        "low": None,
        "high": None,
    }
    assert dashboard()["groups"][0]["hit_rate"] is None


def test_single_observation_unknown_denominator_and_known_zero(now):
    item = lock(**SINGLE)
    now.now += 8 * DAY
    initial = record(item, complete=False, a={"actions": 0})
    assert initial["outcome"]["primary"]["rate_a"] is None
    final = record(item, a={"base": 0, "actions": 0})
    assert final["outcome"]["status"] == "observation"
    assert final["outcome"]["primary"]["rate_a"] is None
    assert final["outcome"]["primary"]["rate_b"] is None


@pytest.mark.parametrize(
    "patch",
    [
        {"published_at": START - 1, "window_end": START - 1 + 7 * DAY},
        {"window_end": START + 8 * DAY},
        {"window_end": START + DAY},
        {"a": {"base": 100, "actions": 101}},
        {"a": {"base": 0, "actions": 1}},
        {"a": {"base": 1, "actions": True}},
        {"a": {"base": 3, "actions": 2, "guard": 1}},
        {"a": {"base": 3}},
        {"b": None},
        {"complete": "true"},
        {"source": ""},
    ],
)
def test_refuse_bad_time_counts_or_scope(now, patch):
    item = lock()
    now.now += 9 * DAY
    record(item, 422, **patch)
    assert dashboard()["items"][0]["outcome"] is None


def test_no_early_look_and_fill_only_missing_values(now):
    item = lock()
    now.now += 7 * DAY
    record(item, 422)
    now.now += 1
    partial = record(item, complete=False, b={"base": 1000})
    assert partial["outcome"]["status"] == "incomplete"
    assert partial["outcome"]["winner"] is None
    assert partial["outcome"]["primary"]["delta"] is None
    record(item, 409, source="另一来源")
    record(item, 409, b={"base": 1001, "actions": 300})
    final = record(item)
    assert final == record(item)
    assert final["outcome"]["status"] == "miss"
    assert final["outcome"]["winner"] == "B"
    assert final["outcome"]["primary"]["low"] > 10
    assert final["outcome"]["primary"]["delta"] == 100
    record(item, 409, a={"base": 1000, "actions": 101})
    history = client.get(BASE + "/history/" + item["id"]).json()["events"]
    assert [e["outcome"]["status"] for e in history] == ["incomplete", "miss"]
    assert dashboard()["items"] == [final]


@pytest.mark.parametrize(
    ("settings", "changes", "status", "winner"),
    [
        ({"prediction": "B"}, {}, "hit", "B"),
        ({"prediction": None}, {}, "abstained", "B"),
        ({}, {"b": {"base": 1000, "actions": 20}}, "hit", "A"),
        ({}, {"disjoint": False}, "invalid", None),
        ({}, {"b": {"base": 1300, "actions": 300}}, "invalid", None),
        ({}, {"a": {"base": 0, "actions": 0}}, "unresolved", None),
        ({}, {"b": {"base": 1000, "actions": 102}}, "unresolved", None),
        ({"min_per_arm": 1001}, {}, "unresolved", None),
        ({"min_gain_pp": 10}, {}, "unresolved", None),
    ],
)
def test_random_decision_gates(now, settings, changes, status, winner):
    item = lock(**settings)
    now.now += 8 * DAY
    answer = record(item, **changes)["outcome"]
    assert (answer["status"], answer["winner"]) == (status, winner)
    if status == "invalid":
        assert answer["primary"]["low"] is None


@pytest.mark.parametrize(
    ("a", "b", "winner"),
    [(100, 200, "B"), (300, 200, None), (110, 110, None), (500, 400, None)],
)
def test_guardrail_uses_its_own_uncertainty(now, a, b, winner):
    item = lock(guard="读者能复述双人价", max_loss_pp=1)
    now.now += 8 * DAY
    record(item, 422)
    result = record(
        item,
        a={"base": 1000, "actions": 100, "guard": a},
        b={"base": 1000, "actions": 200, "guard": b},
    )["outcome"]
    assert result["winner"] == winner
    assert result["guard"]["delta"] == b - a


def test_guardrail_is_symmetric_when_a_is_better(now):
    item = lock(guard="支付用户")
    now.now += 8 * DAY
    result = record(
        item,
        a={"base": 1000, "actions": 200, "guard": 30},
        b={"base": 1000, "actions": 100, "guard": 130},
    )["outcome"]
    assert result["winner"] is None and result["primary"]["high"] < 0


def test_accounts_control_duplicates_and_calibration_uses_only_prior_data(now):
    first = lock()
    second = lock(prediction="B")
    foreign = lock(account="店铺B")
    paid = lock(traffic="paid")
    record_id = "P1"
    now.now += 8 * DAY
    record(first, post_id=record_id)
    record(second, 409, post_id=record_id.lower())
    record(foreign, post_id=record_id)
    assert second["prior"] is None
    now.now += 1
    child = lock(parent_id=first["id"], reason="改用受众提出的问题")
    assert child["prior"]["misses"] == 1
    lock(422, parent_id=paid["id"])
    lock(422, parent_id=foreign["id"])
    record(second, post_id="P2")
    result = dashboard()
    assert len(result["groups"]) == 3
    lane = next(
        g
        for g in result["groups"]
        if g["account"] == "店铺A" and g["traffic"] == "organic"
    )
    assert lane["total"] == 3 and lane["decided"] == 2 and lane["pending"] == 1
    assert lane["hit_rate"] == 0.5 and lane["misses"] == 1
    assert (
        next(r for r in result["items"] if r["id"] == child["id"])["prior"]["misses"]
        == 1
    )


def test_dated_natural_notes_use_independent_windows_and_prevent_duplicates(now):
    dual = lock(**NATURAL)
    single = lock(**SINGLE)
    now.now += 16 * DAY
    second = {
        "b_post_id": "p2",
        "b_published_at": START + 8 * DAY,
        "b_window_end": START + 15 * DAY,
    }
    record(dual, 422, b_post_id="p2")
    record(dual, 422, **{**second, "b_window_end": START + 15 * DAY - 1})
    record(
        dual,
        422,
        b_post_id="P-07",
        b_published_at=START + 2,
        b_window_end=START + 2 + 7 * DAY,
    )
    result = record(dual, **second)
    assert result["outcome"]["status"] == "observation"
    record(
        single,
        409,
        post_id="P2",
        published_at=START + 7 * DAY,
        window_end=START + 14 * DAY,
    )
    record(single, post_id="P2", published_at=START + DAY, window_end=START + 8 * DAY)


def test_historical_observations_are_unweighted_and_exclude_missing_denominators(now):
    now.now += 28 * DAY
    for i, counts in enumerate(((0, 0), (100, 20), (1000, 5))):
        item = lock(**SINGLE)
        record(
            item,
            post_id=str(i),
            published_at=START,
            window_end=START + 7 * DAY,
            a={"base": counts[0], "actions": counts[1]},
        )
    cohort = dashboard()["groups"][0]
    assert cohort["observations"] == 2 and cohort["median_per_thousand"] == 102.5


def test_api_does_not_reflect_raw_credentials():
    broken = client.post(BASE + "/lock", json={**PLAN, "key": "not-a-real-secret"})
    assert broken.status_code == 422 and "not-a-real-secret" not in broken.text
    assert broken.headers["cache-control"] == "no-store"


def csv_payload(item, **patch):
    template = client.get(BASE + "/template/" + item["id"])
    assert template.status_code == 200 and template.text.startswith("\ufeff")
    parsed = csv.DictReader(StringIO(template.content.decode("utf-8-sig")))
    row = next(parsed)
    row.update(
        post_id="667",
        source="后台，双人价",
        published_at=START + 1,
        window_end=START + 1 + 7 * DAY,
        a_base=1000,
        a_actions=120,
        b_base=1000,
        b_actions=300,
        complete="true",
        disjoint="1",
    )
    row.update(patch)
    file = StringIO()
    writer = csv.DictWriter(file, fieldnames=parsed.fieldnames)
    writer.writeheader()
    writer.writerow(row)
    return file.getvalue().encode("utf-8-sig")


def upload(item, content, expected):
    response = client.post(
        BASE + "/import",
        data={"id": item["id"]},
        files={"file": ("results.csv", content, "text/csv")},
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_no_pick_denominator_counts_unresolved_trials(now):
    item = lock(prediction=None)
    now.now += 8 * DAY
    record(item, b={"base": 1000, "actions": 101})
    lane = dashboard()["groups"][0]
    assert lane["unresolved"] == 1 and lane["abstained"] == 0
    assert lane["no_pick_rate"] == 1 and lane["hit_rate"] is None
    assert item["plan"]["rule_version"]


def test_follow_requires_eligible_denominator():
    lock(422, **SINGLE, goal="follow")
    lock(**{**SINGLE, "goal": "follow", "denominator": "eligible"})


def test_corrupt_snapshot_has_inspectable_error():
    lock()
    with storage.connect() as db:
        db.execute("UPDATE xhs_outcomes_v1 SET frozen='}'")
    response = TestClient(app, raise_server_exceptions=False).get(BASE + "/dashboard")
    assert response.status_code == 409


def test_csv_is_bound_to_plan_and_selection(now):
    a = lock()
    b = lock(account="另一店铺")
    now.now += 8 * DAY
    content = csv_payload(a)
    upload(b, content, 422)
    upload(a, csv_payload(a, digest=b["digest"]), 422)
    upload(a, csv_payload(a, unit="events"), 422)
    upload(a, csv_payload(a, complete="maybe"), 422)
    upload(a, csv_payload(a, a_base="1.2"), 422)
    upload(a, content + b"1,2,3\n", 422)
    upload(a, b"\xff\xfe", 422)
    upload(a, b"x" * 65537, 413)
    result = upload(a, content, 200)
    assert result["outcome"]["status"] == "miss"
    assert len(result["outcome"]["csv_sha256"]) == 64
    assert upload(a, content, 200) == result


def test_csv_partial_can_fill_all_b_later(now):
    item = lock()
    now.now += 8 * DAY
    result = upload(item, csv_payload(item, b_base="", b_actions="", complete="0"), 200)
    assert result["outcome"]["status"] == "incomplete"
    assert result["outcome"]["record"]["b"]["base"] is None
    assert upload(item, csv_payload(item), 200)["outcome"]["status"] == "miss"


def test_single_variant_empty_is_distinct_from_zero(now):
    item = lock(**SINGLE)
    now.now += 8 * DAY
    upload(item, csv_payload(item, b_base=0, b_actions=0), 422)
    result = upload(item, csv_payload(item, b_base="", b_actions="", a_actions=0), 200)
    assert result["outcome"]["primary"]["rate_a"] == 0


@pytest.mark.parametrize(
    ("field", "a", "b"), [("frozen", "店铺A", "店铺C"), ("history", "P-07", "P-08")]
)
def test_ledger_refuses_changed_snapshots(now, field, a, b):
    item = lock()
    now.now += 8 * DAY
    record(item)
    with storage.connect() as db:
        if field == "history":
            db.execute(
                "UPDATE xhs_outcomes_v1 SET history=replace(history,?,?)", (a, b)
            )
        else:
            db.execute("UPDATE xhs_outcomes_v1 SET frozen=replace(frozen,?,?)", (a, b))
    assert client.get(BASE + "/dashboard").status_code == 409
    record(item, 409)

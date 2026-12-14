import csv
import io
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from trueintent import creator_ledger as ledger
from trueintent import storage
from trueintent.api import app
from trueintent.creator import DAY, Trial

URL = "/api/review/creator/ledger"
START = 1750000000
PLAN = {
    "platform": "B站",
    "account": "模拟",
    "format": "视频",
    "audience": "老粉",
    "trial_id": "01",
    "factor": "title",
    "metric": "completed",
    "method": "词组",
    "a": "显存",
    "b": "量化",
    "pick": "A",
    "randomized_single_change": True,
}
client = TestClient(app)


@pytest.fixture(autouse=True)
def local_db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "trials.db")
    clock = SimpleNamespace(now=START)
    monkeypatch.setattr(ledger, "time", SimpleNamespace(time=lambda: clock.now))
    return clock


def lock(**changes):
    r = client.post(URL, json={**PLAN, **changes})
    assert r.status_code == 200, r.text
    return r.json()


def row(receipt, post="post", a=100, b=210):
    start = receipt["locked_at"] + 1
    return [
        receipt["lock_id"],
        post,
        start,
        start + 7 * DAY,
        1000,
        500,
        400,
        300,
        a,
        "",
        1000,
        410,
        360,
        300,
        b,
        "",
    ]


def upload(*rows):
    buf = io.StringIO()
    csv.writer(buf).writerows([ledger.HEADER, *rows])
    return client.post(
        URL + "/import",
        files={"file": ("results.csv", buf.getvalue().encode("utf-8-sig"))},
    )


def test_seal_and_window(local_db):
    item = lock()
    assert item == lock()
    assert client.post(URL, json={**PLAN, "metric": "clicks"}).status_code == 409
    assert (
        client.post(URL, json={**PLAN, "randomized_single_change": False}).status_code
        == 422
    )
    assert client.post(URL, json={**PLAN, "a": "量化"}).status_code == 422
    text = client.get(URL + "/template", params={"lock_id": item["lock_id"]}).text
    assert list(csv.reader(io.StringIO(text))) == [
        ledger.HEADER,
        [item["lock_id"]] + [""] * (len(ledger.HEADER) - 1),
    ]
    r = row(item)
    local_db.now = r[3] - 1
    assert upload(r).status_code == 422
    local_db.now += 1
    for i, value in [
        (0, "wrong"),
        (1, ""),
        (2, START),
        (3, r[3] - 1),
        (7, 401),
        (8, ""),
        (9, 12),
        (4, -1),
    ]:
        bad = r.copy()
        bad[i] = value
        assert upload(r, bad).status_code == 422
        assert client.get(URL).json()["items"][0]["outcome"] is None
    assert upload(r, r).json() == {"added": 1, "unchanged": 1}
    assert upload(row(item, a=200)).status_code == 422
    assert lock() == item
    assert client.get(URL).json()["groups"][0]["misses"] == 1
    with storage.connect() as db:
        db.execute("UPDATE creator_trials SET plan=replace(plan,'completed','clicks')")
    assert client.get(URL).status_code == 409


def test_miss_replay_and_calibration(local_db):
    first = lock()
    waiting = lock(trial_id="02", pick="B")
    local_db.now += 8 * DAY
    assert upload(row(first)).status_code == 200
    assert upload(row(waiting)).status_code == 422
    later = lock(trial_id="03", pick="B")
    assert later["prior"] == {"probability": 1 / 3, "hits": 0, "misses": 1}
    for key, v in {
        "platform": "抖音",
        "account": "另一个",
        "format": "图文",
        "audience": "新客",
        "factor": "opening",
        "metric": "midpoint",
        "method": "人工",
    }.items():
        assert lock(trial_id=key, **{key: v})["prior"] == first["prior"]
    assert lock(platform="小红书")["prior"] == first["prior"]
    local_db.now += 8 * DAY
    assert upload(row(waiting, "p2"), row(later, "p3")).status_code == 200
    report = client.get(URL).json()
    assert (
        next(t for t in report["items"] if t["trial_id"] == "02")["prior"]
        == first["prior"]
    )
    group = next(g for g in report["groups"] if g["misses"])
    assert group["brier"] == pytest.approx((0.25 + 0.25 + 4 / 9) / 3)
    assert group["advantage"] == pytest.approx(0.11 / 3)
    assert group["probability"] == pytest.approx(0.6)
    cases = client.get(URL + "/failures").json()
    assert len(cases) == 1 and "account" not in cases[0]
    case = cases[0]
    assert (
        case["expected"]["winner"] == "B"
        and "completed" in case["expected"]["opposite"]
    )
    assert (
        ledger.measure(Trial.model_validate(case["trial"]), case["pick"])
        == case["expected"]
    )


def test_abstention_noise_and_sample_ratio(local_db):
    tie = lock()
    abstain = lock(trial_id="02", pick=None)
    bad = lock(trial_id="03")
    off = row(bad, "skew")
    off[4] = 1800
    local_db.now += 8 * DAY
    assert (
        upload(off, row(tie, "tie", 150, 150), row(abstain, "none")).status_code == 200
    )
    g = client.get(URL).json()["groups"][0]
    assert g["invalid"] == g["uncertain"] == g["abstain"] == 1
    assert g["brier"] is None and g["probability"] == 0.5 and g["advantage"] == 0
    assert not client.get(URL + "/failures").json()


@pytest.mark.parametrize("factor", ["opening", "title", "cover"])
def test_factor_and_swap(factor, local_db):
    left = lock(factor=factor, metric="midpoint")
    right = lock(
        factor=factor,
        metric="midpoint",
        trial_id="02",
        pick="B",
        a=PLAN["b"],
        b=PLAN["a"],
    )
    x, y = row(left), row(right, "p2")
    x[7] = 200
    y[4:10], y[10:] = x[10:], x[4:10]
    local_db.now += 8 * DAY
    assert upload(x, y).status_code == 200
    report = client.get(URL).json()
    assert report["groups"][0]["misses"] == 2
    one, two = [r["outcome"]["primary"] for r in report["items"]]
    assert one["delta"] == pytest.approx(-two["delta"])
    assert one["interval"] == pytest.approx([-v for v in reversed(two["interval"])])


@pytest.mark.slow
def test_public_headline_calibration():
    import json
    from pathlib import Path

    from scripts.evaluate_creator_ledger import replay

    root = Path(__file__).resolve().parents[2]
    path = root / "data/upworthy/confirmatory.csv"
    if not path.exists():
        pytest.skip("Upworthy confirmatory split unavailable")
    assert replay(path) == json.loads(
        (root / "reports/creator-ledger.json").read_text()
    )


def test_same_trial_comparator(local_db):
    baseline = {"method": "历史标题", "pick": "B"}
    first = lock(comparator=baseline)
    assert (
        client.post(
            URL, json={**PLAN, "comparator": {**baseline, "pick": "A"}}
        ).status_code
        == 409
    )
    second = lock(trial_id="02", pick="B", comparator=baseline)
    tie = lock(trial_id="03", comparator=baseline)
    skip = lock(trial_id="04", comparator={**baseline, "pick": None})
    local_db.now += 8 * DAY
    assert (
        upload(
            row(first), row(second, "p2"), row(tie, "p3", 150, 150), row(skip, "p4")
        ).status_code
        == 200
    )
    g = client.get(URL).json()["groups"][0]
    assert g["paired"]["历史标题"] == {
        "n": 3,
        "different": 2,
        "gain": pytest.approx(-0.11 / 3),
    }


@pytest.mark.parametrize(
    "mode",
    [
        "ok",
        "position",
        "fiction",
        "repeat",
        "made_up_number",
        "wrong_unit",
        "judge_fiction",
    ],
)
def test_targeted_revision(local_db, monkeypatch, mode):
    from trueintent.provider import ModelClient

    case = lock()
    url = URL + "/" + case["lock_id"] + "/revise"
    body = {
        "provider": {"base_url": "http://localhost/v1", "chat_model": "test"},
        "script": "16GB 显存实测。显存容量增加 3 倍。",
    }
    assert client.post(url, json=body).status_code == 422
    local_db.now += 8 * DAY
    assert upload(row(case)).status_code == 200
    edit = {"text": "16GB 显存实测", "quote": "16GB 显存实测", "reason": "保留条件"}
    if mode == "fiction":
        edit["quote"] = "16GB 显存足够"
    if mode == "repeat":
        edit["text"] = PLAN["b"]
    if mode == "made_up_number":
        edit["text"] = "116GB 显存"
    if mode == "wrong_unit":
        edit.update(text="提速3倍", quote="显存容量增加 3 倍")
    votes = [
        edit,
        {"pick": 2, "quote": "16GB 显存实测", "reason": "具体"},
        {
            "pick": 2 if mode == "position" else 1,
            "quote": "未出现" if mode == "judge_fiction" else "16GB 显存实测",
            "reason": "参数明确",
        },
    ]
    sent = []

    async def mock(self, system, user, image_data_urls):
        sent.append(user)
        return votes[len(sent) - 1], {}

    monkeypatch.setattr(ModelClient, "_request_json", mock)
    res = client.post(url, json=body)
    if mode in ("fiction", "repeat", "made_up_number", "wrong_unit"):
        assert res.status_code == 502 and len(sent) == 1
    else:
        assert res.status_code == 200 and res.json()["pick"] == (
            "B" if mode == "ok" else None
        )
        assert (
            '"lost"' in sent[0] and '"lost"' not in sent[1] and '"won"' not in sent[2]
        )
        assert all("模拟" not in s and "impressions" not in s for s in sent)
    assert len(client.get(URL).json()["items"]) == 1

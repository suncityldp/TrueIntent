import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from trueintent import host_judging as host
from trueintent import journey_funnel as jf
from trueintent import storage
from trueintent.api import app
from trueintent.models import Persona, Provider

EX = Path(__file__).resolve().parents[2] / "examples/journey-v090"
CASES = json.loads((EX / "paired-cases.json").read_text())["cases"]


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "j.db")


def request(n=3, k=2, **kw):
    return jf.JourneyFunnelRequest(
        report_schema_version=2,
        personas=[
            Persona(
                id=f"p{i:02}", budget=4000, segment="后台标签", need="空调", weight=1
            )
            for i in range(n)
        ],
        steps=[
            dict(
                step_index=i,
                step_id=f"event{i}",
                visible_summary=f"本款 {i} 元",
                sku_id="ac",
            )
            for i in range(1, k + 1)
        ],
        **kw,
    )


class Judge:
    def __init__(self, fn):
        self.fn = fn
        self.calls = []

    async def chat_json_raw(self, system, user, **kw):
        self.calls.append((system, user, kw.get("image_data_urls")))
        data = json.loads(user)
        i = int(data["消费者"]["id"][1:])
        k = data["当前正在经历的步骤"]["当前步序号"]
        result = self.fn(i, k)
        if isinstance(result, Exception):
            raise result
        return result, {}, False


def answer(price=None, action="continue"):
    return dict(step_action=action, perceived_price_now=price, direct_intent_score=3)


def run(req, fn, **kwargs):
    return asyncio.run(
        jf.run_journey_funnel(req, client=Judge(fn), save=False, **kwargs)
    )


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_vectors(case):
    req = request(len(case["weights"]), len(case["screens"]))
    for p, w in zip(req.personas, case["weights"]):
        p.weight = w

    def vote(i, k):
        exit_now = case["id"] in {"P0-01", "P0-02"} and i == 0
        return answer(case["screens"][k - 1][i], "abandon" if exit_now else "continue")

    report = run(req, vote)
    step = report["steps"][case["pair"][1] - 1]
    if case["id"] == "P0-01":
        print(
            "baseline",
            step["price_shock_vs_step1"],
            step["price_pair_count"],
            step["mean_perceived_price"],
        )
        assert report["terminal_mean_perceived_price"] == 2999
    pair = step["vs_previous"]
    for alias, key in dict(
        n="pair_count",
        coverage="weighted_coverage",
        cross="cross_sectional_delta",
        delta="delta",
        positive_burden="positive_burden",
        ess="pair_ess",
    ).items():
        expected = case["expected"][alias]
        assert pair[key] == (None if expected is None else pytest.approx(expected))
    if case["id"] in {"P0-01", "P0-02"}:
        assert pair["base_mean"] == 2999 and pair["display_state"] == "individual_only"
        assert report["max_price_shock_step"] is None
    if case["id"] == "P0-03":
        assert pair["relative_delta"] is None and all(
            x["price_unknown_share"] == 0.5 for x in report["steps"]
        )
    if case["id"] in {"V09-04", "V09-06"}:
        assert pair["up_share"] == (0.5 if case["id"] == "V09-04" else 1 / 3)
        assert pair["rankable"] == (case["id"] == "V09-06")


def test_p0_04():
    req = request(10)
    a = run(req, lambda i, k: httpx.ReadTimeout("timeout") if i >= 8 else answer())
    print(
        "baseline",
        a["terminal_completion_share"],
        a["overall_abandon_share"],
        a["unknown_share"],
        a["completion_bounds"],
    )
    assert (
        a["terminal_completion_share"],
        a["overall_abandon_share"],
        a["unknown_share"],
    ) == (0.8, 0, 0.2)
    assert a["completion_bounds"] == [0.8, 1] and a["known_completion_rate"] == 1
    assert a["outcomes"]["technical_failure"]["count"] == 2


def test_p0_06():
    req = request()
    req.steps[0].material_id = "expired"
    req.steps[0].visible_summary = ""
    judge = Judge(lambda i, k: answer())
    with pytest.raises(ValueError):
        asyncio.run(jf.run_journey_funnel(req, client=judge, save=False))
    assert not judge.calls


def test_v09_01():
    def capture(k, txt):
        req = request(1, k, journey_name=f"误导版{k}")
        req.steps[1].visible_summary = txt
        req.steps[-1].visible_summary = f"未来 {k}"
        judge = Judge(lambda i, k: answer(100))
        asyncio.run(jf.run_journey_funnel(req, client=judge, save=False))
        return judge.calls[:2]

    base = capture(3, "现价 100")
    assert base == capture(4, "现价 100")
    alt = capture(3, "现价 200")
    assert base[0] == alt[0] and base[1] != alt[1]
    assert "后台标签" not in str(base)


def test_p0_05_v09_02_03():
    req = request(3, 3)
    judge = Judge(
        lambda i, k: (
            answer()
            if k == 1
            else [
                answer(12, "abandon"),
                answer(None, "backtrack"),
                httpx.ReadTimeout("timeout"),
            ][i]
        )
    )
    report = asyncio.run(jf.run_journey_funnel(req, client=judge, save=False))
    assert [t["outcome"] for t in report["persona_trajectories"]] == [
        "abandoned",
        "needs_review",
        "technical_failure",
    ]
    assert not report["steps"][2]["entered_count"] and len(judge.calls) == 7
    r = run(
        request(2),
        lambda i, k: {} if i else answer(None, "backtrack" if k == 2 else "continue"),
    )
    assert (
        r["known_completion_rate"] is None
        and r["outcomes"]["invalid_response"]["count"] == 1
    )
    assert all(t["final_intent_0_100"] is None for t in r["persona_trajectories"])
    control = {}

    def retry(i, k):
        if control["attempts"] == 1:
            return httpx.ReadTimeout("timeout")
        if i == 0 and k == 2:
            control["cancelled"] = True
        return answer(0)

    req.provider = Provider(
        base_url="http://localhost", chat_model="fake", max_concurrency=1
    )
    result = run(request(3, provider=req.provider), retry, control=control)
    assert result["outcomes"]["completed"]["count"] == 1
    assert result["outcomes"]["cancelled"]["count"] == 2
    assert result["steps"][0]["answered_count"] == 1 and control["attempts"] == 3


def test_v09_05_07_19():
    r = run(request(3, 3), lambda i, k: answer([0, 200, 150][k - 1]))
    assert r["steps"][1]["vs_first"]["relative_delta"] is None
    assert r["steps"][1]["vs_first"]["delta"] == 200
    r = run(request(3, 3), lambda i, k: answer([300, 100, 250][k - 1]))
    assert (
        r["max_price_shock_step"] is None
        and r["max_adjacent_shock_step"]["vs_previous"]["delta"] == 150
    )
    r = run(request(3, 3), lambda i, k: answer([100, None, 130][k - 1]))
    assert (
        r["steps"][-1]["vs_first"]["delta"] == 30
        and r["steps"][-1]["vs_previous"]["delta"] is None
    )
    for action in (
        lambda i, k: answer(99, "abandon"),
        lambda i, k: httpx.ReadTimeout("timeout"),
    ):
        r = run(request(), action)
        assert r["terminal_mean_perceived_price"] is None
        assert r["steps"][-1]["price_unknown_share"] is None
        json.dumps(r, allow_nan=False)
    assert r["top_dropoff_step"] is None and r["unknown_share"] == 1


def test_p0_07_08_v09_08_09():
    from trueintent.models import GroundTruthLedger, VisibleStimulus
    from trueintent.promo_compliance import (
        condition_check,
        price_facts,
        scan_promo_rules,
    )

    def scan(txt):
        return scan_promo_rules(
            VisibleStimulus(display_title=txt),
            GroundTruthLedger(
                true_list_price=2999,
                true_net_price=2500,
                mandatory_conditions=["北京且旧机回收"],
                subsidy_cap_amount=500,
            ),
        )

    for text in (
        "仅限北京，补贴后到手价 2500 元",
        "仅限北京，补贴后到手价 ￥2,500.00，优惠券封顶 500 元",
    ):
        x = scan(text)
        assert x["condition_checks"][0]["parts"][1]["status"] == "missing"
        assert "undisclosed_subsidy_cap" in {f["code"] for f in x["findings"]}
    x = scan("北京旧机回收，单台补贴封顶 500 元，到手价 2500 元")
    assert not x["findings"]
    facts = price_facts("199 元/月，定金 99，起价 1,999，实付 2,999 同屏")
    assert [f["role"] for f in facts] == ["installment", "deposit", "start", "total"]
    assert condition_check("高空费另计", "免高空费")["status"] == "contradicted"
    assert condition_check("北京或上海", "北京")["status"] == "partial"
    assert condition_check("北京或上海", "北京或上海")["status"] == "disclosed"
    assert condition_check("北京且(上海或杭州)", "北京")["status"] == "unknown"


def test_p1_09_10_v09_10():
    req = request(3, 3)
    req.steps[0].sku_id = "small"
    for k, s in enumerate(req.steps):
        s.scenario = jf.Scenario(
            sku_id=s.sku_id,
            unit_price=1999 if not k else 2799,
            fees=[dict(id="high", name="高空费", amount=200, disclosed_at=3)]
            if k == 2
            else [],
        )
    r = run(req, lambda i, k: answer([1999, 2799, 2999][k - 1]))
    assert r["steps"][1]["quotes"]["p00"]["decomposition"]["base"] == 800
    assert r["steps"][2]["quotes"]["p00"]["decomposition"]["fee"] == 200
    assert r["steps"][2]["vs_first"]["delta"] is None
    req = request()
    for s in req.steps:
        s.scenario = jf.Scenario(
            sku_id="ac",
            unit_price=2999,
            fees=[dict(id="high", name="高空费", amount=200)],
            rules=[
                dict(
                    id="trade",
                    kind="trade_in",
                    amount=500,
                    source_text="交旧机减500",
                    eligibility="unknown",
                )
            ],
            bindings={"p00": "yes", "p01": "no"},
            groups={"yes": {"trade": "eligible"}, "no": {"trade": "ineligible"}},
        )
    m = run(req, lambda i, k: answer(2499))["steps"][0]
    assert [q["final_price"] for q in m["quotes"].values()] == [2699, 3199, None]
    assert (
        m["quotes"]["p02"]["possible_gap"] == [200, 700]
        and m["verifiable"]["count"] == 2
    )
    for s in req.steps:
        s.scenario = jf.Scenario(sku_id="ac", unit_price=2999)
    r = run(req, lambda i, k: answer(2499 if k == 1 else 2999))
    assert [m["mean_signed_gap"] for m in r["steps"]] == [500, 0]
    d = r["steps"][1]["quotes"]["p00"]["decomposition"]
    assert d["delta_t"] == 0 and d["delta_g"] == -500 and d["delta_p"] == 500


def test_unconfirmed_not_ranked():
    req = request()
    for s in req.steps:
        s.sku_id = None
    report = run(req, lambda i, k: answer(k * 100))
    assert report["max_price_shock_step"] is None
    assert report["steps"][1]["vs_first"]["raw_person_delta"] == 100


def test_p1_11_v09_11_12():
    import base64
    from io import BytesIO

    from PIL import Image, ImageDraw
    from trueintent import mobile_ingest as mob

    def shot(price, time):
        img = Image.new("RGB", (540, 960), "white")
        draw = ImageDraw.Draw(img)
        draw.text((25, 10), str(time), fill="black")
        draw.text((100, 200), str(price), fill="black")
        draw.text((120, 450), "13800000000", fill="red")
        buf = BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()

    frames = [(shot(p, i), "frame.png", i) for i, p in enumerate([2499, 2499, 2999])]
    data = mob.dedup_keyframe_sequence(frames)
    assert len(data["candidates"]) == 3 and data["kept_count"] == 2
    assert (
        data["steps"][-1]["timestamp_ms"] == 2000
        and data["steps"][-1]["stage_type_guess"] == "other"
    )
    assert mob.dedup_keyframe_sequence(frames[:1])["guidance"].startswith("请补帧")
    assert (
        mob.dedup_keyframe_sequence(
            [(shot(1000 + i, i), "x.png", i) for i in range(13)]
        )["kept_count"]
        == 13
    )
    sliced = mob.slice_long_screenshot(frames[0][0], target_aspect_ratio=1.2)["slices"]
    assert sliced[1]["overlap_px"] > 0 and sliced[0]["user_action_guess"] == "阅读顺序"
    mid = data["steps"][0]["material_id"]
    with TestClient(app) as api:
        assert (
            api.post(
                "/api/materials/redact",
                json={
                    "material_id": mid,
                    "regions": [{"bbox_norm": [0.9, 0, 0.2, 0.2]}],
                },
            ).status_code
            == 422
        )
        mids = [c["material_id"] for c in data["candidates"]]
        assert api.post(
            "/api/materials/focus",
            json={
                "material_ids": mids,
                "regions": [
                    {"role": "动画", "bbox_norm": [0, 0, 1, 0.1]},
                    {"role": "价格", "bbox_norm": [0.1, 0.18, 0.3, 0.1]},
                ],
            },
        ).json() == [mids[2]]
        masked = api.post(
            "/api/materials/redact",
            json={"material_id": mid, "regions": [{"bbox_norm": [0.1, 0.4, 0.5, 0.2]}]},
        ).json()
    req = request(
        1,
        provider=Provider(
            chat_model="test", base_url="http://localhost", enable_vision=True
        ),
    )
    req.steps[0].material_id = masked["material_id"]
    judge = Judge(lambda i, k: answer(100))
    asyncio.run(jf.run_journey_funnel(req, client=judge, save=False))
    img = Image.open(BytesIO(base64.b64decode(judge.calls[0][2][0].split(",")[1])))
    assert img.getpixel((130, 454)) == (0, 0, 0)


def test_v09_10_14_replay():
    legacy = {
        "id": "old",
        "created_at": "2001",
        "steps": [{"price_shock_vs_step1": 500}],
    }
    storage.save_journey_eval(legacy)
    with TestClient(app) as client:
        for _ in range(2):
            storage._INITIALIZED_PATHS.clear()
            assert client.get("/api/journey/old").json()["adapter"] == "legacy_v1"
        assert storage.get_journey_eval("old") == legacy
        req = request()
        req.steps[0].material_id = "deleted"
        req.steps[0].revision = 4
        r = run(req, lambda i, k: answer(k * 100))
        storage.save_journey_eval(r)
        assert (
            client.get("/api/journey/" + r["id"]).json()["steps"][0]["material_status"]
            == "原图不可用"
        )
        replay = client.post("/api/journey/replay/" + r["id"], json={}).json()
        assert replay["snapshot_id"] == r["snapshot_id"]
        changed = client.post(
            "/api/journey/replay/" + r["id"],
            json={"event1": {"sku_id": "ac", "unit_price": 200}},
        ).json()
        assert (
            changed["steps"][0]["mean_signed_gap"] == 100
            and changed["revision_type"] == "仅重算账本"
        )
        assert changed["snapshot"]["events"] == r["snapshot"]["events"]
        assert changed["snapshot"]["request"]["steps"][0]["revision"] == 4


def test_p0_04_v09_15_16(monkeypatch):
    req = request(10)

    def compare(fn, edit=None):
        a = jf.JourneySpec(id="A", name="A", steps=req.steps)
        b = a.model_copy(deep=True)
        b.id = "B"
        if edit:
            edit(b)
        judge = Judge(fn)
        r = asyncio.run(
            jf.run_journey_compare(
                jf.JourneyCompareRequest(
                    journey_a=a,
                    journey_b=b,
                    report_schema_version=2,
                    personas=req.personas,
                    target_step_id="event1",
                    factor="资格",
                ),
                client=judge,
                save=False,
            )
        )
        return r["comparison"], judge.calls

    n = 0

    def partial(i, k):
        nonlocal n
        n += 1
        return httpx.ReadTimeout("timeout") if n <= 20 and i >= 8 else answer(100)

    c, _ = compare(partial)
    assert c["paired_count"] == 8 and c["completion_bounds_pp"] == [0, 20]
    assert c["terminal_completion_diff_b_minus_a_pp"] == 0 and c["leader_id"] is None
    c, _ = compare(lambda i, k: answer(100))
    assert (
        c["metrics"]["price_event1"]["value"] == 0
        and c["metrics"]["intent"]["value"] is None
    )
    c, _ = compare(
        lambda i, k: answer(100), lambda b: setattr(b.steps[1], "step_id", "other")
    )
    assert not c["single_variable"] and c["metrics"]["mae"]["value"] is None
    c, _ = compare(
        lambda i, k: answer(100),
        lambda b: setattr(
            b.steps[0], "scenario", jf.Scenario(sku_id="ac", unit_price=200)
        ),
    )
    assert any("scenario" in x for x in c["confounds"])
    from copy import deepcopy
    from trueintent.journey_compare import compare as compare_reports

    original = run(req, lambda i, k: answer(100))
    parent = deepcopy(original)
    parent["snapshot"]["model"]["name"] = "different-model"
    parent["snapshot"]["request"]["personas"][0]["weight"] = 9
    monkeypatch.setattr(storage, "get_journey_eval", lambda _: parent)
    spec = jf.JourneySpec(id="A", name="A", steps=req.steps)
    other = deepcopy(original)
    other["steps"][1]["image_hash"] = "changed-image"
    comparison = compare_reports(
        original,
        other,
        jf.JourneyCompareRequest(
            journey_a=spec,
            journey_b=spec.model_copy(update={"id": "B"}),
            personas=req.personas,
            target_step_id="event1",
            factor="资格",
            parent_id="prior",
            report_schema_version=2,
        ),
    )
    assert not comparison["single_variable"]
    for reason in ("name", "personas", "image_hash"):
        assert any(reason in item for item in comparison["confounds"])
    n = 0

    def exit_a(i, k):
        nonlocal n
        n += 1
        return answer(100, "abandon" if n <= 10 else "continue")

    c, calls = compare(
        exit_a, lambda b: setattr(b.steps[0], "visible_summary", "文字改动")
    )
    assert len(calls) == 30 and c["terminal_completion_diff_a_minus_b"] == -1
    assert c["terminal_completion_diff_b_minus_a_pp"] == 100 and c["single_variable"]
    assert all(
        not json.loads(msg)["此前步骤心智记忆"]["已看步骤摘要"]
        for _, msg, _ in calls
        if json.loads(msg)["当前正在经历的步骤"]["当前步序号"] == 1
    )


def test_v09_01_02_03_13_host():
    from trueintent import journey_demo, mcp_server

    payload = journey_demo.draft("A")

    def prepare(body):
        return asyncio.run(
            host.prepare_host_judging(
                host.HostPrepareRequest(scenario="journey_funnel", payload=body)
            )
        )

    def send(p, answers):
        return asyncio.run(
            host.aggregate_host_judging(
                host.HostAggregateRequest(packet_id=p["packet_id"], judgments=answers)
            )
        )

    a = prepare(payload)
    import copy

    alt = copy.deepcopy(payload)
    alt["steps"][-1]["visible_summary"] = "未来9999"
    alt["steps"][0]["scenario"]["unit_price"] = 7500
    alt["journey_name"] = "不传任务名"
    alt["steps"].append(dict(step_index=4, visible_summary="追加"))
    b = prepare(alt)
    assert a["copy_tasks"] == b["copy_tasks"]
    answers = {x["task_id"]: answer(2499) for x in a["tasks"]}
    with pytest.raises(ValueError):
        send(b, answers)
    second = send(a, answers)
    assert send(a, answers) == second
    second_alt = send(b, {x["task_id"]: answer(2499) for x in b["tasks"]})
    assert second["copy_tasks"] == second_alt["copy_tasks"]
    ids = [x["task_id"] for x in second["tasks"]]
    third = send(
        second,
        {
            ids[0]: answer(1, "abandon"),
            ids[1]: answer(1, "backtrack"),
            ids[3]: answer(99),
        },
    )
    assert (
        len(third["tasks"]) == 1
        and third["tasks"][0]["prompt"]["消费者"]["id"] == "p03"
    )
    final = send(third, {third["tasks"][0]["task_id"]: answer(100)})
    assert (
        final["outcomes"]["needs_review"]["count"] == 1
        and final["outcomes"]["technical_failure"]["count"] == 3
    )
    bad = request().model_dump(mode="json")
    bad["steps"][0].update(visible_summary="", material_id="expired")
    with pytest.raises(ValueError):
        prepare(bad)
    pre = asyncio.run(
        mcp_server.call_tool(
            "trueintent_evaluate_app_journey", dict(bad, preflight_only=True)
        )
    )
    assert not pre["ready"]


def test_v09_13_18_20_api_and_mcp(monkeypatch):
    from trueintent import journey_demo, mcp_server

    payload = journey_demo.draft("A")
    script = journey_demo.Script()

    async def fixed(self, *args, **kw):
        return await script.chat_json_raw(*args, **kw)

    monkeypatch.setattr(jf.ModelClient, "chat_json_raw", fixed)
    payload.update(
        provider={
            "base_url": "http://localhost",
            "chat_model": "fixed",
            "enable_vision": True,
            "api_key": "secret09",
        }
    )
    with TestClient(app) as api:
        a = api.post("/api/journey/evaluate", json=payload).json()
        b = asyncio.run(
            mcp_server.call_tool("trueintent_evaluate_app_journey", payload)
        )
        packet = asyncio.run(
            host.prepare_host_judging(
                host.HostPrepareRequest(scenario="journey_funnel", payload=payload)
            )
        )
        for responses in journey_demo.fixture()["responses"]["A"]:
            replies = {
                t["task_id"]: vote for t, vote in zip(packet["tasks"], responses)
            }
            packet = asyncio.run(
                host.aggregate_host_judging(
                    host.HostAggregateRequest(
                        packet_id=packet["packet_id"], judgments=replies
                    )
                )
            )
        for other in (
            b,
            packet,
            api.get("/api/journey/" + a["id"]).json(),
            api.post("/api/journey/demo/run", json=payload).json(),
        ):
            for k in (
                "evidence",
                "warnings",
                "outcomes",
                "findings",
                "terminal_mean_perceived_price",
            ):
                assert a[k] == other[k]
        exported = api.get("/api/journey/export/" + a["id"])
        assert "secret09" not in exported.text and "data:image" not in exported.text
        assert [m["vs_previous"]["delta"] for m in a["steps"][1:]] == [166.67, 333.33]
        assert (
            a["steps"][-1]["vs_first"]["delta"] == 500 and a["steps"][0]["mae"] == 500
        )
        assert a["overall_abandon_share"] == 1 / 6 and a["steps"][-1]["mae"] == 0
        assert api.post("/api/journey/jobs", json=payload).status_code == 200


def test_p1_12_v09_17_business():
    from copy import deepcopy

    from trueintent import journey_business as jb

    r = run(request(), lambda i, k: answer(100 * k))
    bindings = []
    outcomes = []
    for v, n, refund, cost in [("A", 40, 8, 24800), ("B", 36, 1, 26350)]:
        plan = jb.Plan(
            campaign_id="demo",
            experiment_id="demo",
            variant_id=v,
            sku_id="ac",
            audience_id="all",
            measurement_start="2090-01-01T00:00:00Z",
            measurement_end="2090-01-02T00:00:00Z",
        )
        binding = jb.bind(r, plan)
        bindings.append(binding)
        outcomes.append(
            dict(
                id=binding["id"],
                binding_id=binding["binding_id"],
                variant_id=v,
                snapshot_id=r["snapshot_id"],
                assigned_users=1000,
                paid_users=n,
                refund_or_cancel_users=refund,
                gmv=1000 * n,
                refund_amount=1000 * refund,
                total_cost=cost,
                observed_at="2090-01-03T00:00:00Z",
            )
        )
    rows = jb.reconcile(bindings, outcomes)["rows"]
    assert [
        (x["paid_rate"], x["net_rate"], x["contribution_per_100"]) for x in rows
    ] == [(0.04, 0.032, 720), (0.036, 0.035, 865)]
    assert rows[1]["contribution_per_100"] - rows[0]["contribution_per_100"] == 145
    for patch in [
        dict(snapshot_id="wrong"),
        dict(observed_at="2010-01-03T00:00:00Z"),
        dict(variant_id="wrong"),
    ]:
        with pytest.raises(ValueError):
            jb.reconcile(bindings, [dict(outcomes[0], **patch), outcomes[1]])
    bad = deepcopy(bindings)
    bad[0]["features"]["refund_amount"] = 0
    with pytest.raises(ValueError):
        jb.reconcile(bad, outcomes)
    with pytest.raises(ValueError):
        jb.reconcile(bindings, outcomes + [outcomes[1]])
    outcomes[0].pop("total_cost")
    assert jb.reconcile(bindings, outcomes)["rows"][0]["contribution_per_100"] is None


def test_p0_06_v09_01_12_wire(monkeypatch):
    from trueintent import journey_demo

    seen = []

    async def wire(self, url, **kw):
        seen.append(kw["json"]["messages"])
        return httpx.Response(
            200,
            json={
                "model": "fixed-v2",
                "choices": [{"message": {"content": json.dumps(answer(200))}}],
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", wire)
    req = jf.JourneyFunnelRequest.model_validate(journey_demo.draft("A"))
    req.provider = Provider(
        base_url="http://localhost", enable_vision=True, chat_model="wire"
    )

    def send():
        return asyncio.run(jf.run_journey_funnel(req, save=False))

    req.personas = req.personas[:1]
    send()
    req.steps[2].visible_price_text = "隐藏后价"
    req.steps.append(jf.JourneyStep(step_index=4, visible_summary="追加末屏"))
    req.steps[0].scenario.unit_price = type(req.steps[0].scenario.unit_price)("888")
    send()
    assert seen[:2] == seen[3:5]
    req.steps[1].visible_price_text = "更改本屏"
    send()
    assert seen[7] == seen[0] and seen[8] != seen[1]
    assert all(len(s[1]["content"]) == 2 for s in seen[:3])
    q = jf.inspect_inputs(req)[0]
    req.steps[0].expected_image_hash = q["steps"][0]["image_hash"]
    req.steps[0].material_id = "bad"
    count = len(seen)
    with pytest.raises(ValueError):
        send()
    assert len(seen) == count
    req.steps[0].expected_image_hash = None
    r = send()
    assert r["data_quality"]["steps"][0]["input_mode"] == "text_only"
    assert isinstance(seen[count][1]["content"], str)


@pytest.mark.parametrize(
    "bad", [None, {}, {"step_action": "buy"}, {"step_action": False}]
)
def test_invalid_actions(bad):
    with pytest.raises(ValueError):
        jf.normalize_journey_step_response(bad)


@pytest.mark.parametrize("bad", [-1, float("inf"), "199", True])
def test_no_imputed_price_or_intent(bad):
    r = jf.normalize_journey_step_response(
        dict(step_action="continue", perceived_price_now=bad)
    )
    assert r["perceived_price_now"] is None and r["price_unknown_reason"]
    assert r["intent_score_0_100"] is r["direct_intent_score"] is None


def test_no_orphan_completion_or_duplicate():
    req = request(1, 3)
    for indexes in [[3], [1, 3], [1, 1, 2, 3], [1, 2, 3, 3]]:
        records = [
            dict(
                status="ok",
                persona_id="p00",
                step_index=k,
                response=jf.normalize_journey_step_response(answer(10)),
            )
            for k in indexes
        ]
        r = jf.aggregate_journey_records(
            records,
            req.steps,
            req.personas,
            journey_name="bad",
            app_platform="other",
            ground_truth_ledger=None,
            seed=42,
            chat_model="test",
            version=2,
        )
        assert r["terminal_completion_share"] == 0 and r["unknown_share"] == 1


def test_ab_gate_and_scope():
    req = request()
    b = jf.JourneySpec(id="B", name="B", steps=req.steps).model_copy(deep=True)
    a = jf.JourneySpec(id="A", name="A", steps=req.steps)
    cmp = jf.JourneyCompareRequest(
        journey_a=a, journey_b=b, personas=req.personas, report_schema_version=2
    )
    judge = Judge(lambda i, k: answer())
    for invalid in ["", "banner.png", "见截图", "13800000000"]:
        b.steps[0].visible_summary = invalid
        with pytest.raises(ValueError):
            asyncio.run(jf.run_journey_compare(cmp, client=judge, save=False))
        assert not judge.calls
    b.steps[0].visible_summary = ""
    b.steps[0].visible_price_text = "100 元"
    q = jf.inspect_inputs(cmp)[0]
    assert q["ready"] and q["steps"][2]["input_mode"] == "price_only"

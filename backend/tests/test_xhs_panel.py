"""Transport-level tests of incremental, goal-blind card and page simulations."""

import base64
import json
from copy import deepcopy
from functools import partial
from io import BytesIO

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from trueintent import storage
from trueintent import xhs_panel as panel

app = FastAPI()
app.include_router(panel.router, prefix="/api/review")
BASE = "/api/review/creator/xhs/panel/"
TOKEN = "never-print-this-token"
GEO = "original-image-metadata"
A = "桌面整理思路"
B = "小书桌怎么整理"
BODY = "先拍桌面，再把工具分组，抽屉里放备用件。"
QUERY = "桌面整理参考"
FIRST = "封面读者甲"
SECOND = "封面读者乙"


def picture(color="red", kind="JPEG"):
    exif = Image.Exif()
    exif[270] = GEO
    out = BytesIO()
    Image.new("RGB", (100, 128), color).save(out, kind, exif=exif)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def card(quote=A, choice="open"):
    return {
        "decision": choice,
        "expectation": "想看怎么分类",
        "hesitation": "怕收不下",
        "reason": "跟我的书桌很像",
        "quote": quote,
    }


def step(quote=BODY, choice="finish", fact="备用件放抽屉", action="收藏"):
    return {
        "decision": choice,
        "quote": quote,
        "reason": "我能照着做",
        "retelling": fact,
        "action": action,
    }


def vote(pick):
    return {"pick": pick, "reason": "按动作比较"}


class Exchange:
    def __init__(self):
        self.data = {
            "a": {"title": A, "body": BODY, "cover_text": "找工具更方便"},
            "personas": [FIRST],
            "goal": "save",
            "entry": "feed",
            "query": "",
            "provider": {
                "base_url": "https://xhs.invalid/v1",
                "chat_model": "test-panel",
                "api_key": TOKEN,
                "call_budget": 100,
                "use_cache": True,
                "request_timeout_seconds": 7,
                "enable_vision": True,
            },
        }
        self.replies = []
        self.calls = []
        self.images = []
        self.client = TestClient(app)

    def post(self, route, **extra):
        result = self.client.post(BASE + route, json={**self.data, **extra})
        assert (
            TOKEN not in result.text
            and "base64" not in result.text
            and "xhs.invalid" not in result.text
        )
        return result

    def estimate(self):
        r = self.post("estimate")
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        return r.json()

    def run(self):
        plan = self.estimate()
        assert not self.calls
        r = self.post("run", fingerprint=plan["fingerprint"], consent=True)
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        result = r.json()
        assert result["calls"] == len(self.calls) <= plan["max_calls"]
        assert result["images"] == sum(map(len, self.images)) <= plan["max_images"]
        return result

    def pair(self):
        self.data["b"] = {**self.data["a"], "title": B}

    def serve(self, request):
        assert request.url == httpx.URL("https://xhs.invalid/v1/chat/completions")
        assert request.headers["Authorization"] == "Bearer " + TOKEN
        assert request.extensions["timeout"]["read"] == 7
        payload = json.loads(request.content)
        assert set(payload) == {"messages", "model", "temperature"}
        assert len(payload["messages"]) == 2
        assert TOKEN not in str(payload)
        content = payload["messages"][1]["content"]
        images = []
        if isinstance(content, list):
            for item in content[1:]:
                raw = base64.b64decode(item["image_url"]["url"].split(",")[1])
                assert GEO.encode() not in raw
                images.append(raw)
            content = content[0]["text"]
        self.calls.append(json.loads(content.splitlines()[-1]))
        self.images.append(images)
        reply = self.replies[len(self.calls) - 1]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx.Response(reply, text=TOKEN)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(reply)}}]}
        )


@pytest.fixture
def x(monkeypatch):
    exchange = Exchange()
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        partial(httpx.AsyncClient, transport=httpx.MockTransport(exchange.serve)),
    )

    def fail(*args, **kwargs):
        pytest.fail("试读不应读写模型缓存")

    for name in ("get_model_cache", "set_model_cache"):
        monkeypatch.setattr(storage, name, fail)
    return exchange


def test_incremental_search_then_stop(x):
    x.data.update(entry="search", query=QUERY)
    x.data["a"].update(
        body=BODY + "\n最后一段", pages=[{"text": "内页动作"}, {"text": "不会看到"}]
    )
    x.replies = [
        card(),
        step(choice="continue", fact="记住第一段"),
        step("内页动作", "stop"),
    ]
    report = x.run()
    assert report["calls"] == 3 and report["max_calls"] == 5
    one, two, three = x.calls
    assert all(call["query"] == QUERY for call in x.calls)
    assert (
        set(one) == {"persona", "query", "entry", "card"} and one["card"]["title"] == A
    )
    assert one["card"]["cover_text"] == "找工具更方便"
    assert BODY not in str(one) and two["text"] == BODY and "内页动作" not in str(two)
    assert three["text"] == "内页动作" and three["previous"] == "记住第一段"
    for hidden in ("最后一段", "不会看到", "objective", "save", "goal"):
        assert hidden not in str(x.calls)
    path = report["results"][0]["paths"][0]
    assert path["status"] == "stopped" and path["steps"][-1]["stage"] == "图 2 · 内页 1"
    assert path["steps"][-1]["verified"] and path["steps"][-1]["quote"] == "内页动作"


def test_natural_images_do_not_include_local_transcription(x):
    x.data["a"].update(
        image=picture(), pages=[{"text": "隐藏校对稿", "image": picture("blue")}]
    )
    x.data.update(mode="natural", query="隐藏的搜索词")
    x.replies = [card(), step(choice="continue"), step("校对稿")]
    r = x.run()
    assert list(map(len, x.images)) == [1, 0, 1]
    assert r["images"] == r["max_images"] == 2
    assert not any(
        s in str(x.calls) for s in ("找工具更方便", "隐藏校对稿", "隐藏的搜索词")
    )
    assert "text" not in x.calls[2]
    assert r["results"][0]["paths"][0]["steps"][-1]["quote"] == "校对稿"


def test_skip_does_not_disclose_any_detail_or_auto_vote(x):
    x.pair()
    x.replies = [card(A, "skip"), card(B, "skip")]
    r = x.run()
    assert r["summary"]["abstained"] == 1 and not r["pick"]
    assert r["calls"] == 2 and BODY not in str(x.calls)
    assert all(p["status"] == "skipped" for p in r["results"][0]["paths"])


def test_only_reached_pages_may_support_a_quote(x):
    x.pair()
    x.data["a"]["pages"] = [{"text": "尚未读到的页面"}]
    x.replies = [card(), step("尚未读到的页面", "stop"), card(B), step()]
    r = x.run()
    assert r["calls"] == 4
    assert r["summary"]["insufficient"] == 1
    path = r["results"][0]["paths"][0]
    assert (
        path["error"]
        and not path["steps"][-1]["verified"]
        and path["steps"][-1]["quote"] == ""
    )
    assert "尚未读到的页面" not in str(x.calls)


@pytest.mark.parametrize(
    ("picks", "expected", "pick"),
    [
        ((1, 2), "stable", "A"),
        ((2, 1), "stable", "B"),
        ((2, 2), "reversed", None),
        ((1, 0), "abstained", None),
    ],
)
def test_pair_position_maps_to_correct_identity(x, picks, expected, pick):
    x.pair()
    x.replies = [card(), step(), card(B), step(), *map(vote, picks)]
    report = x.run()
    role = report["results"][0]
    assert role["status"] == expected and role["pick"] == pick
    assert (
        report["pick"] is None
    )  # One simulated reader is never an aggregate recommendation.
    assert (
        "objective" not in str(x.calls[:4])
        and B not in str(x.calls[:2])
        and A not in str(x.calls[2:4])
    )
    for call, titles in zip(x.calls[4:], ([A, B], [B, A]), strict=True):
        assert [o["title"] for o in call["options"]] == titles
        assert call["objective"] == panel.GOALS["save"]
        assert "order" not in call and "variant" not in str(call)


@pytest.mark.parametrize("second_vote", [1, 2])
def test_personas_not_pooled_without_agreement(x, second_vote):
    x.pair()
    x.data["personas"] = [FIRST, SECOND]
    for p in (1, second_vote):
        x.replies.extend([card(), step(), card(B), step(), vote(p), vote(3 - p)])
    result = x.run()
    assert result["pick"] == ("A" if second_vote == 1 else None)
    assert result["summary"]["valid"] == 2
    assert FIRST not in str(x.calls[6:]) and SECOND not in str(x.calls[:6])
    assert result["calls"] == 12


def test_each_cross_pair_changes_just_one_field_and_swaps_order(x):
    x.pair()
    x.data.update(cross=True)
    x.data["a"]["image"] = picture()
    x.data["b"].update(image=picture("blue"), cover_text="备用件放哪里")
    x.replies = [card(), step(), card(B), step(), vote(1), vote(2)] + [
        vote(2),
        vote(1),
    ] * 4
    result = x.run()
    assert result["calls"] == result["max_calls"] == 14
    assert result["images"] == result["max_images"] == 22
    assert result["factor"] == "bundle"
    cross = result["results"][0]["cross"]
    assert len(cross) == 4 and all(c["pick"] == "B" for c in cross)
    for i, c in enumerate(cross):
        index = 6 + 2 * i
        forward, back = x.calls[index : index + 2]
        assert "objective" not in forward and "path" not in str(back)
        a, b = forward["options"]
        assert a["title"] == back["options"][1]["title"]
        assert a["cover_text"] == back["options"][1]["cover_text"]
        assert x.images[index] == list(reversed(x.images[index + 1]))
        if c["factor"] == "title":
            assert a["title"] != b["title"] and a["cover_text"] == b["cover_text"]
            assert x.images[index][0] == x.images[index][1]
        else:
            assert a["title"] == b["title"] and a["cover_text"] != b["cover_text"]
            assert x.images[index][0] != x.images[index][1]


@pytest.mark.parametrize(
    "reason",
    ["wrong_action", "invented_price", "contradiction", "open_same_card", "general"],
)
def test_no_ranking_with_bad_evidence_or_wrong_objective(x, reason):
    x.pair()
    x.replies = [card(), step(), card(B), step(), vote(1), vote(2)]
    if reason == "wrong_action":
        x.data["goal"] = "book"
    if reason == "invented_price":
        x.replies[1] = step(fact="套装只要288元")
    if reason == "contradiction":
        x.data["a"]["cover_text"] = "体验课双人168元"
        x.data["a"]["body"] = "体验课每人168元，双人336元。"
        x.replies[1] = step(x.data["a"]["body"])
    if reason == "open_same_card":
        x.data["goal"] = "open"
        x.data["b"].update(title=A, body="只改正文")
        x.replies[2:4] = [card(), step("只改正文")]
    if reason == "general":
        x.data["goal"] = "general"
    member = x.run()["results"][0]
    assert member["status"] == "insufficient" and not member["pick"]


@pytest.mark.parametrize(
    "bad",
    [
        "empty",
        "duplicate",
        "missing_query",
        "invalid_page",
        "bad_cover",
        "missing_image",
        "over_pages",
        "identical",
        "cross_missing",
        "cross_body",
        "credentials",
        "no_vision",
        "bad_last_image",
        "hidden_only",
    ],
)
def test_estimate_rejects_before_client_setup(x, bad):
    data = x.data
    if bad == "empty":
        data.update(personas=[])
    if bad == "duplicate":
        data.update(personas=["same", " SAME "])
    if bad == "missing_query":
        data["entry"] = "search"
    if bad == "invalid_page":
        data["a"]["pages"] = [{"text": " "}]
    if bad == "bad_cover":
        data["a"]["image"] = picture(kind="PNG")
    if bad == "missing_image":
        data["mode"] = "natural"
    if bad == "over_pages":
        data["a"]["pages"] = [{"text": str(i)} for i in range(13)]
    if bad == "identical":
        data["b"] = deepcopy(data["a"])
    if bad == "cross_missing":
        data["cross"] = True
    if bad == "cross_body":
        x.pair()
        data["cross"] = True
        data["b"].update(cover_text="新封面", body="不一样")
    if bad == "credentials":
        data["provider"]["base_url"] = f"https://user:{TOKEN}@xhs.invalid"
    if bad == "no_vision":
        data["provider"]["enable_vision"] = False
        data["a"]["image"] = picture()
    if bad == "bad_last_image":
        data["a"]["pages"] = [
            {"text": "可以读"},
            {"image": "data:image/jpeg;base64,%%%"},
        ]
    if bad == "hidden_only":
        data["a"]["image"] = picture()
        data["mode"] = "natural"
        data["b"] = {**data["a"], "cover_text": "只在人工校对层改变"}
    assert x.post("estimate").status_code == 422 and not x.calls


@pytest.mark.parametrize(
    "bad",
    [
        "consent",
        "string",
        "stale",
        "changed_provider",
        "stale_goal",
        "budget",
        "malformed",
    ],
)
def test_run_requires_budget_and_bound_confirmation(x, bad):
    if bad == "budget":
        x.data["provider"]["call_budget"] = 1
    plan = x.estimate()
    assert plan["budget_ok"] == (bad != "budget")
    if bad == "stale":
        x.data["a"]["pages"] = [{"text": "新增页面"}]
    if bad == "changed_provider":
        x.data["provider"]["base_url"] = "https://other.invalid/v1"
    if bad == "stale_goal":
        x.data["goal"] = "open"
    if bad == "malformed":
        x.data["provider"]["api_key"] = {"value": TOKEN}
    consent = {"consent": False, "string": "true"}.get(bad, True)
    result = x.post("run", consent=consent, fingerprint=plan["fingerprint"])
    assert result.status_code == (
        409 if bad in {"stale", "changed_provider", "stale_goal"} else 422
    )
    assert not x.calls


def test_model_echo_is_blocked_before_further_requests(x):
    x.replies = [{**card(), "expectation": TOKEN}]
    r = x.post("run", consent=True, fingerprint=x.estimate()["fingerprint"])
    assert r.status_code == 502 and len(x.calls) == 1


@pytest.mark.parametrize(
    "bad",
    [httpx.ReadTimeout(TOKEN), httpx.ConnectError(TOKEN), 403, {"raw": TOKEN}, [TOKEN]],
)
def test_fault_preserves_completed_steps_and_stops_spend(x, bad):
    x.pair()
    x.data["personas"] = [FIRST, SECOND]
    x.replies = [card(), bad]
    r = x.run()
    assert r["calls"] == 2 and r["summary"]["incomplete"] == 2 and not r["pick"]
    first = r["results"][0]["paths"][0]
    assert len(first["steps"]) == 1 and first["error"]
    assert r["results"][1]["paths"][0]["status"] == "incomplete"


def test_oversized_request_hidden(x, monkeypatch):
    monkeypatch.setattr(panel, "MAX_BYTES", 10)
    assert x.post("estimate").status_code == 413
    assert not x.calls


def test_click_ballot_not_influenced_by_later_reading(x):
    x.pair()
    x.data["goal"] = "open"
    x.replies = [card(), step(), card(B), step(), vote(1), vote(2)]
    report = x.run()
    assert report["results"][0]["pick"] == "A"
    for call in x.calls[-2:]:
        assert "path" not in str(call) and BODY not in str(call)
        assert "objective" not in call


@pytest.mark.parametrize(
    ("fact", "expected"),
    [("每人168元，双人336元", "single"), ("双人168元", "insufficient")],
)
def test_price_basis_in_retelling(x, fact, expected):
    body = "体验每人168元，两个人一起336元。"
    x.data["a"].update(title="陶艺体验价格", cover_text="陶艺报价", body=body)
    x.replies = [card("陶艺体验价格"), step(body, fact=fact)]
    role = x.run()["results"][0]
    assert role["status"] == expected


def test_guard_is_posthoc_and_blocks_loss(x):
    x.pair()
    x.data["guard"] = "consult"
    x.replies = [card(), step(), card(B), step(action="咨询"), vote(1), vote(2)]
    report = x.run()
    assert report["guard"] == "consult" and report["guard_note"]
    assert "guard" not in str(x.calls) and "有效咨询" not in str(x.calls)
    role = report["results"][0]
    assert role["pick"] is None and "保护" in role["reason"]


def test_guard_remains_unverified_even_when_no_loss(x):
    x.pair()
    x.data["guard"] = "open"
    x.replies = [card(), step(), card(B), step(), vote(1), vote(2)]
    report = x.run()
    assert report["results"][0]["pick"] == "A"
    assert "待观测" in report["guard_note"]


def test_rejects_guard_conflict(x):
    assert x.post("estimate", guard="save").status_code == 422


def test_bounded_quotes_with_page_and_character_offsets(x):
    x.data["a"].update(
        body=BODY + "\n  下一段的内容", pages=[{"text": "这是原图上的文字"}]
    )
    x.replies = [
        card("找工具"),
        step("先拍", choice="continue"),
        step("原图", choice="continue"),
        step("内容"),
    ]
    steps = x.run()["results"][0]["paths"][0]["steps"]
    for s, source, page, whole in zip(
        steps,
        ("cover", "body", "page", "body"),
        (1, None, 2, None),
        ("找工具更方便", x.data["a"]["body"], "这是原图上的文字", x.data["a"]["body"]),
        strict=True,
    ):
        anchor = s["location"]
        assert anchor["page"] == page and anchor["source"] == source
        assert whole[anchor["start"] : anchor["end"]] == s["quote"]


def test_token_in_copy_never_sent(x):
    x.data["a"]["body"] += " " + TOKEN
    assert x.post("estimate").status_code in (422, 502)
    assert not x.calls

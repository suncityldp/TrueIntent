"""No live model calls. Verify both outbound requests at the HTTP transport layer."""

import base64
import json
from functools import partial
from io import BytesIO

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from trueintent import storage, xhs_reader

app = FastAPI()
app.include_router(xhs_reader.router, prefix="/api/review")
URL = "/api/review/creator/xhs/reader"
KEY = "private-model-token"
GEO = "camera-private-tag"


def photo(fmt="JPEG", width=42):
    buf = BytesIO()
    metadata = Image.Exif()
    metadata[270] = GEO
    Image.new("RGB", (width, 32), "red").save(buf, fmt, exif=metadata)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


@pytest.fixture
def exchange(monkeypatch):
    data = {
        "note": {
            "title": "租房书桌收纳",
            "cover_text": "3步理清线缆",
            "audience": "小户型租客",
            "body": "书桌整理实测，3步理清线缆。先拍照，再分组，最后固定。",
            "goal": "consult",
            "keywords": ["走线夹"],
        },
        "provider": {
            "chat_model": "test-reader",
            "base_url": "https://reader.invalid/v1",
            "api_key": KEY,
            "use_cache": True,
            "call_budget": 2,
            "request_timeout_seconds": 9,
        },
        "consent": True,
    }
    replies = [
        {"expectation": "想看不用钻孔的具体方法", "hesitation": "怕拆除后留胶"},
        {
            "verdict": "met",
            "quote": "3步理清线缆。先拍照，再分组，最后固定。",
            "reason": "给出了三个能复现的操作",
            "title": "租房书桌怎么理线",
            "cover_text": "理线3步",
            "opening": "先拍照，再分组，最后固定。",
        },
    ]
    requests = []

    def fake(request):
        assert request.url == httpx.URL("https://reader.invalid/v1/chat/completions")
        assert request.headers["Authorization"] == "Bearer " + KEY
        assert request.extensions["timeout"]["read"] == 9
        payload = json.loads(request.content)
        assert set(payload) == {"model", "temperature", "messages"}
        assert KEY not in str(payload)
        requests.append(payload)
        reply = replies[len(requests) - 1]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx.Response(reply, text=KEY)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(reply)}}]}
        )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        partial(httpx.AsyncClient, transport=httpx.MockTransport(fake)),
    )

    def not_cached(*args, **kwargs):
        pytest.fail("试读不应读写模型缓存")

    for fn in ["get_model_cache", "set_model_cache"]:
        monkeypatch.setattr(storage, fn, not_cached)
    return data, replies, requests


def test_blind_card_then_full_note(exchange):
    data, replies, calls = exchange
    res = TestClient(app).post(URL, json=data)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    assert res.json() == {"model": "test-reader", **replies[0], **replies[1]}
    assert len(calls) == 2
    first, second = [c["messages"][1]["content"] for c in calls]
    assert all(data["note"][k] in first for k in ["title", "cover_text", "audience"])
    for secret in [data["note"]["body"], "走线夹", "consult"]:
        assert secret not in str(calls[0]) and secret in second
    assert replies[0]["hesitation"] in second and replies[0]["expectation"] in second
    assert KEY not in res.text and "reader.invalid" not in res.text


def test_one_metadata_free_thumbnail_and_no_image_on_body_pass(exchange):
    data, _, calls = exchange
    data["image"] = photo()
    data["provider"]["enable_vision"] = True
    assert GEO.encode() in base64.b64decode(data["image"].split(",")[1])
    res = TestClient(app).post(URL, json=data)
    assert res.status_code == 200 and len(calls) == 2
    first, second = [c["messages"][1]["content"] for c in calls]
    assert [x["type"] for x in first] == ["text", "image_url"]
    sent = base64.b64decode(first[1]["image_url"]["url"].split(",")[1])
    assert GEO.encode() not in sent
    with Image.open(BytesIO(sent)) as image:
        assert image.size == (42, 32) and image.format == "JPEG"
    assert isinstance(second, str) and "base64" not in second
    assert "base64" not in res.text


@pytest.mark.parametrize(
    "invalid",
    [
        "consent",
        "string_consent",
        "blank",
        "budget",
        "no_model",
        "no_vision",
        "bad_data",
        "not_jpeg",
        "oversize",
        "credential",
        "provider",
        "bad_url",
        "oversize_request",
    ],
)
def test_preflight_rejects_before_transport(exchange, invalid):
    data, _, calls = exchange
    if invalid == "consent":
        data["consent"] = False
    if invalid == "string_consent":
        data["consent"] = "true"
    if invalid == "blank":
        data["provider"]["chat_model"] = " "
    if invalid == "budget":
        data["provider"]["call_budget"] = 1
    if invalid == "no_model":
        data.pop("provider")
    if invalid == "no_vision":
        data["image"] = photo()
    if invalid in ["bad_data", "not_jpeg", "oversize"]:
        data["provider"]["enable_vision"] = True
        data["image"] = {
            "bad_data": "data:image/jpeg;base64,%%%",
            "not_jpeg": photo("PNG"),
            "oversize": photo(width=1281),
        }[invalid]
    if invalid == "credential":
        data["provider"]["base_url"] = "http://user:" + KEY + "@reader.invalid"
    if invalid == "bad_url":
        data["provider"]["base_url"] = "https://"
    if invalid == "provider":
        data["provider"]["api_key"] = {"invalid": KEY}
    if invalid == "oversize_request":
        data["image"] = "x" * (2 * 1024 * 1024)
    res = TestClient(app).post(URL, json=data)
    assert res.status_code == (413 if invalid == "oversize_request" else 422)
    assert KEY not in res.text and "base64" not in res.text
    assert not calls


@pytest.mark.parametrize(
    "bad_quote", ["", "3步理清线缆，直接夹紧。", "先拍照", "3天理清线缆。"]
)
def test_no_recommendation_on_missing_quote_or_wrong_units(exchange, bad_quote):
    data, replies, _ = exchange
    if bad_quote.startswith("3天"):
        data["note"]["body"] = bad_quote
    replies[1]["quote"] = bad_quote
    result = TestClient(app).post(URL, json=data).json()
    assert result["verdict"] == "unknown"
    assert not any(result[k] for k in ("title", "cover_text", "opening"))
    if bad_quote not in data["note"]["body"]:
        assert not result["quote"]


def test_no_extra_numbers_in_suggested_text(exchange):
    data, replies, _ = exchange
    replies[1]["opening"] = "整理只需30秒"
    result = TestClient(app).post(URL, json=data).json()
    assert result["verdict"] == "met" and result["quote"]
    assert not any(result[k] for k in ("title", "cover_text", "opening"))


def test_met_cannot_hide_conditions_outside_the_model_quote(exchange):
    data, replies, _ = exchange
    data["note"].update(
        title="所有人都能免费安装",
        cover_text="免费服务",
        body="安装服务免费。需另付上门费。",
    )
    replies[1]["quote"] = "安装服务免费。"
    result = TestClient(app).post(URL, json=data).json()
    assert result["verdict"] == "unknown" and not result["title"]


@pytest.mark.parametrize(("index", "key"), [(0, "expectation"), (1, "reason")])
def test_even_a_valid_model_reply_cannot_echo_credentials(exchange, index, key):
    data, replies, calls = exchange
    replies[index][key] = "意外返回 " + KEY
    response = TestClient(app).post(URL, json=data)
    assert response.status_code == 502 and KEY not in response.text
    assert len(calls) == index + 1


def test_editable_draft_for_partial_evidence(exchange):
    data, replies, _ = exchange
    data["note"]["title"] = "一次解决收纳和清洁"
    replies[1].update(verdict="partial", reason="正文没说明清洁步骤，先写收纳。")
    result = TestClient(app).post(URL, json=data).json()
    assert result["verdict"] == "partial" and result["title"] == replies[1]["title"]


@pytest.mark.parametrize(
    ("index", "bad_reply", "expected"),
    [
        (0, httpx.ReadTimeout(KEY), 504),
        (1, httpx.ConnectError(KEY), 502),
        (0, 403, 502),
        (1, {"verdict": "pass", "detail": KEY}, 502),
        (0, {"expectation": KEY}, 502),
        (1, {"verdict": "met", "quote": KEY}, 502),
    ],
)
def test_no_sensitive_errors_or_retry(exchange, index, bad_reply, expected):
    data, replies, calls = exchange
    replies[index] = bad_reply
    res = TestClient(app).post(URL, json=data)
    assert res.status_code == expected and len(calls) == index + 1
    assert KEY not in res.text

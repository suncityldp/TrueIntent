import asyncio
import base64
import json
from io import BytesIO

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from trueintent.api import app


def jpeg(color):
    out = BytesIO()
    Image.new("RGB", (24, 16), color).save(out, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


A, B, C = map(jpeg, ("red", "blue", "green"))
URL = "/api/review/creator/vision"


@pytest.fixture
def review(monkeypatch):
    body = {
        "provider": {
            "chat_model": "fake",
            "base_url": "http://localhost/v1",
            "enable_vision": True,
            "call_budget": 3,
        },
        "script": "测得 16GB 显存。",
        "options": [
            {"title": "显存实测", "caption": "16GB 显存", "image": A},
            {"title": "提速 3 倍", "caption": "提速", "image": B},
        ],
        "frames": [{"seconds": 1, "image": C}],
    }
    first = {"text": "16gb显存", "subject": "显卡", "hierarchy": "清晰"}
    second = {**first, "text": "提速"}
    finding = {
        "status": "supported",
        "quote": "16GB 显存",
        "reason": "实测",
        "edit": "保留条件",
    }
    replies = [
        {"cards": [first, second], "pick": 1, "reason": "清晰"},
        {"cards": [second, first.copy()], "pick": 2, "reason": "清晰"},
        {"checks": [finding, finding.copy()], "frames": ["开头展示显卡"]},
    ]
    calls = []

    async def request(self, request, **kwargs):
        assert request.url.path == "/v1/chat/completions"
        content = json.loads(request.content)["messages"][1]["content"]
        if isinstance(content, list):
            calls.append(
                (content[0]["text"], [c["image_url"]["url"] for c in content[1:]])
            )
        else:
            calls.append((content, None))
        reply = json.dumps(replies[len(calls) - 1])
        return httpx.Response(
            200, request=request, json={"choices": [{"message": {"content": reply}}]}
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", request)
    return body, replies, calls


def test_blind_order_and_evidence(review):
    body, _, calls = review
    out = TestClient(app).post(URL, json=body).json()
    assert [v for _, v in calls] == [[A, B], [B, A], [C]]
    assert calls[0][0] == calls[1][0] and "16GB" not in calls[0][0]
    assert body["script"] in calls[2][0]
    assert out["pick"] == out["visual_pick"] == "A"
    assert [c["status"] for c in out["checks"]] == ["supported", "unknown"]
    assert out["frames"] == [{"seconds": 1, "note": "开头展示显卡"}]


@pytest.mark.parametrize(
    "case",
    ["position", "same", "fiction", "read", "extra_digit", "blank", "conflict", "tie"],
)
def test_abstain(review, case):
    body, replies, _ = review
    if case == "position":
        replies[1]["pick"] = 1
    elif case == "same":
        body["options"][1]["image"] = A
    elif case == "fiction":
        replies[2]["checks"][0]["quote"] = "16GB 显存够用"
    elif case == "blank":
        body["options"][1]["caption"] = ""
    elif case == "conflict":
        replies[2]["checks"][0]["status"] = "conflict"
    elif case == "tie":
        replies[0]["pick"] = 0
    else:
        replies[1]["cards"][1]["text"] = "10GB显存" if case == "read" else "116GB显存"
    out = TestClient(app).post(URL, json=body).json()
    assert not out["pick"] and out["reason"]
    if case == "fiction":
        assert not out["checks"][0]["quote"]
    if case in {"read", "extra_digit"}:
        assert out["visual_pick"] == "A" and not out["checks"][0]["readback"]


def test_bad_requests(review):
    body, replies, calls = review
    client = TestClient(app)
    for change in [{"enable_vision": False}, {"call_budget": 2}]:
        assert (
            client.post(
                URL, json={**body, "provider": {**body["provider"], **change}}
            ).status_code
            == 422
        )
    assert (
        client.post(
            URL,
            json={
                **body,
                "frames": [{"seconds": 1, "image": "data:image/jpeg;base64,invalid"}],
            },
        ).status_code
        == 422
    )
    assert not calls
    replies[2]["frames"] = []
    assert client.post(URL, json=body).status_code == 502


def test_multiplier_for_wrong_metric(review):
    body, replies, _ = review
    body["script"] = "显存容量增加 3 倍。"
    replies[2]["checks"][1]["quote"] = body["script"]
    replies[0]["pick"], replies[1]["pick"] = 2, 1
    body["frames"] = []
    replies[2]["frames"] = []
    out = TestClient(app).post(URL, json=body).json()
    assert out["visual_pick"] == "B" and out["pick"] is None
    assert out["checks"][1]["status"] == "unknown"


def test_incomplete_ballot(review):
    body, replies, calls = review
    replies[0]["pick"] = True
    response = TestClient(app).post(URL, json=body)
    assert response.status_code == 502 and len(calls) == 1


def joint_data(review):
    body, replies, calls = review
    body["joint"] = True
    body["provider"]["call_budget"] = 5
    body["frames"] = [{"seconds": i + 2.5, "image": C} for i in range(0, 30, 5)]
    replies[2]["frames"] = [
        {
            "seconds": r["seconds"],
            "observation": "显卡",
            "risk": "未见配置",
            "edit": "加入条件",
        }
        for r in body["frames"]
    ]
    replies.extend(
        [
            {"pick": 1, "titles": [1, 1], "covers": [1, 2], "reason": "第一版"},
            {"pick": 2, "titles": [2, 2], "covers": [1, 2], "reason": "第二版"},
        ]
    )
    return body, replies, calls


def test_mcp_joint_review_uses_local_jpegs(review, tmp_path):
    from trueintent import mcp_server

    body, _, calls = joint_data(review)
    for i, item in enumerate(body["options"] + body["frames"]):
        path = tmp_path / f"{i}.jpg"
        path.write_bytes(base64.b64decode(item["image"].split(",")[1]))
        item["image"] = str(path)
    out = asyncio.run(mcp_server.call_tool("trueintent_creator_vision", body))
    assert out["pick"] == "A" and out["joint"]["covers"] == ["A", "B"]
    assert len(calls) == 5 and calls[0][1] == [A, B] and calls[1][1] == [B, A]


def test_joint_order_and_timeline(review):
    body, _, calls = joint_data(review)
    out = TestClient(app).post(URL, json=body).json()
    assert out["pick"] == "A" and out["joint"]["factor"] is None
    assert out["joint"]["covers"] == ["A", "B"]
    assert out["joint"]["titles"] == ["A", "A"]
    assert [x["seconds"] for x in out["timeline"]] == [2.5, 7.5, 12.5, 17.5, 22.5, 27.5]
    assert [c[1] for c in calls] == [[A, B], [B, A], [C] * 6, [A, B], [B, A]]
    payload = [json.loads(c[0].splitlines()[-1]) for c in calls[3:]]
    assert payload[0]["versions"] == payload[1]["versions"][::-1]
    assert (
        payload[0]["script"] == body["script"] and len(payload[1]["observations"]) == 6
    )


@pytest.mark.parametrize(
    "issue",
    [
        "fixed_first",
        "identical",
        "unsupported",
        "ocr",
        "inconsistent",
        "bad_time",
        "wrong_response",
        "budget",
    ],
)
def test_joint_exclusions(review, issue):
    body, replies, calls = joint_data(review)
    if issue == "fixed_first":
        replies[4]["pick"] = 1
    elif issue == "identical":
        body["options"][1] = body["options"][0]
    elif issue == "unsupported":
        replies[2]["checks"][0]["quote"] = "未写过的引文"
    elif issue == "ocr":
        replies[0]["cards"][0]["text"] = "10GB显存"
    elif issue == "inconsistent":
        body["options"][1]["title"] = body["options"][0]["title"]
    elif issue == "bad_time":
        body["frames"][1]["seconds"] = 1
    elif issue == "wrong_response":
        replies[2]["frames"].reverse()
    else:
        body["provider"]["call_budget"] = 4
    res = TestClient(app).post(URL, json=body)
    if issue in ("bad_time", "budget"):
        assert res.status_code == 422 and not calls
    elif issue == "wrong_response":
        assert res.status_code == 502 and len(calls) == 3
    else:
        assert (
            res.status_code == 200 and not res.json()["pick"] and res.json()["reason"]
        )


def test_joint_same_cover_allows_title_test(review):
    body, replies, _ = joint_data(review)
    body["options"][1].update(caption="16GB显存", image=A)
    replies[0]["cards"][1]["text"] = "16GB显存"
    out = TestClient(app).post(URL, json=body).json()
    assert out["pick"] == "A" and out["joint"]["factor"] == "title"
    assert out["visual_pick"] is None

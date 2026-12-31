import asyncio
import json
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from trueintent import mcp_server
from trueintent.api import app
from trueintent.xhs import Note, analyze

BASE = "/api/review/creator/xhs"
ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)
DEMO = {
    "platform": "xiaohongshu",
    "title": "咖啡工坊双人共168元",
    "cover_text": "只要168元",
    "body": "拼配课每人168元，两个人336元。先闻香，再比较产地。",
    "audience": "不喝苦咖啡的新手",
    "goal": "consult",
    "keywords": ["咖啡", "拼配课"],
}


def call(args):
    reply = asyncio.run(
        mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "trueintent_creator_preflight", "arguments": args},
            }
        )
    )["result"]
    assert not reply["isError"], reply
    return json.loads(reply["content"][0]["text"])


def test_web_and_agent_same_result_and_legacy_preserved():
    r = client.post(BASE, json=DEMO)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    answer = call(DEMO)
    assert answer.pop("cover") is None
    assert r.json() == answer
    assert "每人" in next(
        f["advice"] for f in answer["findings"] if f["code"] == "scope_title"
    )
    old = call({"a": "我的标题", "b": "旧标题", "script": "老用法可以使用。"})
    assert old.keys() == {"a", "b", "drafts", "ranking"}


@pytest.mark.parametrize(
    ("title", "body", "risk"),
    [
        ("报名后10天送达", "下单当天确认。10天发货，14天送达。", True),
        ("报名后10天发货", "下单当天确认。10天发货，14天送达。", False),
        ("两款耳机对比", "① 适合小耳朵。\n② 戴眼镜也能使用。", False),
        ("3步复刻", "1. 先量尺寸。\n2. 再看安装位置。", True),
        ("租房摄影｜附预算表", "用手机实拍。拍摄过程特别开心。", True),
        ("附可复制话术", "模板示例：请告诉我交接时间，备用钥匙交给谁？", False),
        ("定金100元", "定金100元，尾款400元，合计500元。", False),
        ("一口价100元", "定金100元，尾款400元，合计500元。", True),
        ("新生首单免费", "仅限新生首单免费，其他人付费。", False),
        ("全场免费", "仅限新生首单免费，其他人付费。", True),
        ("售价200元", "售价200元，不另收费。", False),
        ("7天提速3倍", "我试了7天。成本翻了3倍。", True),
        ("别信全网第一", "说清楚成本和实际区别。", False),
    ],
)
def test_context(title, body, risk):
    data = analyze(Note(title=title, body=body))
    assert (
        any(
            f["severity"] == "risk"
            and f["category"] in ("promise", "condition", "hype")
            for f in data["findings"]
        )
        == risk
    ), data


def test_tag_is_not_body_evidence_or_a_factual_resolution():
    note = Note(
        title="8天学会",
        cover_text="",
        body="先拍照，再分析。 #8天学会",
        keywords=["学会"],
    )
    result = analyze(note)
    assert result["unmatched"] == ["8天"]
    assert result["terms"][0]["places"] == ["title"]
    assert "no_cover" in {f["code"] for f in result["findings"]}


def test_api_does_not_return_secrets():
    for d in [
        {"platform": "unknown"},
        {"title": ""},
        {"keywords": ["secret"] * 12},
        {"token": "secret"},
    ]:
        r = client.post(BASE, json={**DEMO, **d})
        assert r.status_code == 422 and "secret" not in r.text


def test_cover_upload_requires_confirmation_and_returns_no_source(tmp_path):
    stream = BytesIO()
    Image.new("RGB", (720, 960), "white").save(stream, format="PNG")
    file = {"file": ("private.png", stream.getvalue(), "image/png")}
    assert client.post(BASE + "/cover", files=file).status_code == 422
    r = client.post(
        BASE + "/cover", files=file, data={"redacted": "true", "use_ocr": "false"}
    )
    assert r.status_code == 200 and r.json()["ocr_status"] == "disabled"
    assert (
        "private" not in r.text
        and r.json()["width"] == 720
        and "no-store" in r.headers["cache-control"]
    )
    assert (
        client.post(
            BASE + "/cover",
            files={"file": ("broken", "oops")},
            data={"redacted": "true"},
        ).status_code
        == 422
    )
    r = client.post(
        BASE + "/reader",
        json={"note": DEMO, "consent": False, "provider": {"api_key": "private"}},
    )
    assert r.status_code == 422 and "private" not in r.text

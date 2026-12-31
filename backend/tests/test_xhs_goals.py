"""Editorial tasks are independent of entry point. Legacy and V2 share evidence rules."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from trueintent import mcp_server
from trueintent.api import app
from trueintent.xhs import Note, analyze

API = "/api/review/creator/xhs"
client = TestClient(app)
TECH = {
    "title": "千问4越聊越笨？先查历史思考",
    "cover_text": "又重复查文件了？",
    "keywords": ["千问4", "历史思考"],
    "audience": "本地运行的开发者",
    "body": "千问 4 为什么又重复查同一张表？我用两轮对话重现了问题。先检查客户端是否保留历史思考，再核对模板。图 2 是开关位置。你用哪个框架，在哪一步出现重复？",
}
SHOP = {
    "title": "陶艺体验，双人共168元",
    "cover_text": "周末做个早餐碗",
    "body": "陶艺体验每人168元，两个人一起是336元。费用含泥料与烧制。成品另约时间到店取件。",
    "keywords": ["陶艺体验"],
}


@pytest.mark.parametrize(
    ("name", "match"),
    [
        ("千问 4", True),
        ("千问４", True),
        ("千问40", False),
        ("千问 40", False),
        ("千问4.5", False),
        ("千问3", False),
    ],
)
def test_keyword_boundaries(name, match):
    result = analyze(
        Note(
            title="千问4排查",
            body=name + " 出现重复操作时，先检查上下文设置。",
            keywords=["千问4"],
            goal="search",
        )
    )
    assert ("body" in result["terms"][0]["places"]) == match


def post(note=TECH, objective="general", pages=(), **kw):
    response = client.post(
        API,
        json={
            **note,
            "brief": {"version": 2, "objective": objective, **kw},
            "pages": pages,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_same_article_different_reader_tasks():
    save = post(objective="save", entry="search", query="千问4")
    comment = post(objective="comment", entry="search", query="千问4")
    assert "收藏" in save["decision"]["metric"]
    assert "评论" in comment["decision"]["metric"]
    for key in ["lead", "outline", "cover_plan", "titles"]:
        assert save["drafts"][key] != comment["drafts"][key], key
    assert "预算" not in post(objective="consult")["drafts"]["closing"]
    assert post(objective="consult")["decision"]["state"] == "need_evidence"
    assert save["decision"]["keep"] and comment["decision"]["keep"]


def test_entry_only_does_not_lock_a_goal():
    d = post(intent="想让搜索来的两个人问还有没有位置")
    assert d["decision"]["objective"] == "general"
    assert d["decision"]["suggested"]["entry"] == "search"
    assert d["decision"]["suggested"]["objective"] == "consult"
    assert (
        post(entry="profile", objective="save")["decision"]["entry_check"]
        != post(entry="feed", objective="save")["decision"]["entry_check"]
    )


def test_preserve_price_evidence_even_when_optimizing_clicks():
    for goal in ("open", "consult", "save"):
        r = post(SHOP, goal)
        assert r["decision"]["state"] == "verify"
        assert "336" in r["decision"]["source"]
        assert "336" in r["drafts"]["lead"]
        assert not any("共168元" in t for t in r["drafts"]["titles"])


def test_old_and_new_parameters_never_silently_collide():
    assert client.post(API, json={**TECH, "goal": "search"}).status_code == 200
    for brief in [
        {"version": 1},
        {"objective": "save", "guard": "save"},
        {"entry": "bad"},
    ]:
        assert client.post(API, json={**TECH, "brief": brief}).status_code == 422
    response = client.post(
        API, json={**TECH, "goal": "save", "brief": {"objective": "comment"}}
    )
    assert (
        response.status_code == 422
        and "goal" in response.text
        and "千问4" not in response.text
    )


def test_agent_same_as_web_and_page_provenance():
    data = {
        **TECH,
        "platform": "xiaohongshu",
        "brief": {"objective": "save", "entry": "feed"},
        "pages": ["打开设置后确认开关位置", "打开设置后确认开关位置", ""],
    }
    raw = asyncio.run(
        mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 33,
                "method": "tools/call",
                "params": {"name": "trueintent_creator_preflight", "arguments": data},
            }
        )
    )["result"]
    assert not raw["isError"]
    agent = json.loads(raw["content"][0]["text"])
    assert agent.pop("cover") is None and agent == client.post(API, json=data).json()
    assert [p["action"] for p in agent["pages"]][1:] == ["合并", "待核对"]

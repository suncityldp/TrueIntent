"""The same documented requests must work from both Skills, MCP and HTTP."""

import asyncio
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from trueintent import mcp_server, storage
from trueintent.api import app

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".agents/skills/trueintent"
PLUGIN = ROOT / ".agents/plugins/trueintent"
HTTP = "/api/review/creator/xhs"


def request(**args):
    return asyncio.run(
        mcp_server.call_tool(
            "trueintent_creator_preflight", {"platform": "xiaohongshu", **args}
        )
    )


def examples():
    text = (SKILL / "references/xhs.md").read_text("utf8")
    return [
        json.loads(block)
        for block in re.findall(r"\x60{3}json\n(.*?)\n\x60{3}", text, re.DOTALL)
    ]


def test_plugin_is_in_sync():
    meta = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text("utf8"))
    assert (
        meta["version"]
        == json.loads((PLUGIN / "plugin.json").read_text("utf8"))["version"]
    )
    assert (PLUGIN / meta["mcpServers"]).is_file()

    def files(directory):
        return {
            f.relative_to(directory): f.read_bytes() for f in directory.rglob("*.md")
        }

    assert files(SKILL) == files(PLUGIN / meta["skills"] / "trueintent")
    assert "panel_estimate" in (SKILL / "SKILL.md").read_text("utf8")


def test_xhs_skill_sample_and_consent():
    note, plan, _ = examples()
    result = request(**note)
    note.pop("platform")
    assert (
        result["decision"] == TestClient(app).post(HTTP, json=note).json()["decision"]
    )
    assert "336" in result["decision"]["first"]
    assert len(request(action="catalog")["goals"]) == 14
    data = plan["data"]
    data["provider"] = {
        "base_url": "http://127.0.0.1:1/v1",
        "chat_model": "local",
        "call_budget": 1,
    }
    estimate = request(**plan)
    assert estimate["max_calls"] == 32 and not estimate["budget_ok"]
    with pytest.raises(ValueError):
        request(
            action="panel_run",
            data={**data, "consent": True, "fingerprint": estimate["fingerprint"]},
        )
    with pytest.raises(ValueError) as error:
        request(action="panel_run", data={"provider": {"api_key": "NEVER_ECHO"}})
    assert "NEVER_ECHO" not in str(error.value)


def test_ledger_shared_in_both_directions(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "test.sqlite3")
    client = TestClient(app)
    _, _, plan = examples()
    with pytest.raises(ValueError):
        request(**plan)
    plan["data"]["confirmed"] = True
    oid = request(**plan)["id"]
    assert client.get(f"{HTTP}/outcomes/history/{oid}").json() == request(
        action="outcome_history", id=oid
    )
    plan["data"]["account"] = "另一家店"
    other = client.post(f"{HTTP}/outcomes/lock", json=plan["data"]).json()["id"]
    assert other != oid and request(action="outcome_history", id=other) == {
        "id": other,
        "events": [],
    }

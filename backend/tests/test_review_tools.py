"""Cross-client contracts for review and creator experiments."""

import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from trueintent import __version__, creator_ledger, mcp_server, review_tools, storage
from trueintent.api import app
from trueintent.provider import ModelClient

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "frontend/public"
WEB = "/api/review/"
client = TestClient(app)


def run(action, error=False, **arguments):
    message = {
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "trueintent_" + action, "arguments": arguments},
    }
    result = asyncio.run(mcp_server.handle_message(message))["result"]
    text = result["content"][0]["text"]
    assert result["isError"] == error, text
    return text if error else json.loads(text)


def test_catalog_and_clients_match():
    plugin = ROOT / ".agents/plugins/trueintent"
    for file in [plugin / "plugin.json", ROOT / "extensions/chrome-sidebar/manifest.json",
                 ROOT / "frontend/package.json", ROOT / "frontend/package-lock.json"]:
        assert json.loads(file.read_text("utf8"))["version"] == __version__
    names = [item["name"] for item in mcp_server.TOOLS]
    assert len(set(names)) == len(names) == 38
    assert len(review_tools.ACTIONS) == 14
    assert len(set(names) - set(review_tools.ACTIONS)) == 24
    skills = ROOT / ".agents/skills/trueintent"
    for filename in ["SKILL.md", "references/workspace.md", "references/journey-v0.9.md", "references/commerce.md"]:
        assert (skills / filename).read_bytes() == (plugin / "skills/trueintent" / filename).read_bytes()
    catalog = (skills / "references/workspace.md").read_text("utf8")
    assert set(re.findall(r"\btrueintent_[a-z_]+", catalog)) == set(names)
    assert set(re.findall(r"\btrueintent_(?:review|creator|campaign)_[a-z_]+", catalog)) == set(review_tools.ACTIONS)
    sidebar = ROOT / "extensions/chrome-sidebar"
    html = (sidebar / "sidepanel.html").read_text("utf8")
    buttons = set(re.findall('data-desk="([^"]+)"', html))
    assert buttons == {"review", "campaign", "creator/compare", "creator/forecast", "creator/ledger"}
    creator = (ROOT / "frontend/src/Creator.tsx").read_text("utf8")
    assert all("#creator/" + tab in creator for tab in ("forecast", "ledger", "draft"))
    assert "trueintent-draft" in (sidebar / "creator.js").read_text("utf8")
    assert "trueintent-draft" in (ROOT / "frontend/src/Preflight.tsx").read_text("utf8")
    routes = {path for path in app.openapi()["paths"] if path.startswith(WEB)}
    assert routes == {WEB + p for p in (
        "allocate", "analyze", "freeze", "settle", "creator/compare", "creator/forecast",
        "creator/preflight", "creator/vision", "creator/ledger", "creator/ledger/template",
        "creator/xhs", "creator/xhs/cover", "creator/xhs/reader",
        "creator/xhs/panel/estimate", "creator/xhs/panel/run",
        "creator/xhs/outcomes/dashboard", "creator/xhs/outcomes/lock",
        "creator/xhs/outcomes/record", "creator/xhs/outcomes/history/{lock_id}",
        "creator/xhs/outcomes/template/{lock_id}", "creator/xhs/outcomes/import",
        "creator/ledger/import", "creator/ledger/failures", "creator/ledger/{lock_id}/revise",
    )}


def test_budget_and_snapshot_match_web(tmp_path):
    history = tmp_path / "history.csv"
    snapshot = tmp_path / "snapshot.csv"
    history.write_text("start,group,arm,clicked,paid,refunded\n" + "0,g,a,0,,\n0,g,b,0,1,\n" * 30)
    snapshot.write_text("start,as_of,group,arm,clicks,paid_clicks,refunded_clicks\n"
                        "1728000,1987200,g,a,50,5,1\n1728000,1987200,g,b,41,3,2\n")
    files = {"history": history.read_bytes(), "snapshot": snapshot.read_bytes()}
    params = {"history_path": str(history), "snapshot_path": str(snapshot)}
    assert run("review_analyze", **params) == client.post(WEB + "analyze", files=files).json()
    run("review_analyze", **params, demo_hours=72, error=True)
    demo = run("review_analyze", demo_hours=72)
    curves = {g["name"]: [p["coverage"] for p in g["shortlist"]["picks"]] for g in demo["groups"]}
    budget = dict(curves=curves, slots=6, target=0.9)
    assert run("review_allocate", **budget) == client.post(WEB + "allocate", json=budget).json()


def test_sealed_campaign():
    campaign, settlement = PUBLIC / "campaign-demo.json", PUBLIC / "settlement-demo.json"
    saved = run("campaign_freeze", campaign_path=str(campaign))
    params = dict(campaign_path=str(campaign), settlement_path=str(settlement))
    web = client.post(WEB + "settle", json=dict(campaign=json.loads(campaign.read_bytes()),
                      saved=saved, settlement=json.loads(settlement.read_bytes())))
    assert web.status_code == 200
    assert run("campaign_settle", **params, saved=saved) == web.json()
    run("campaign_settle", **params, saved={**saved, "pick": "edited"}, error=True)


def test_creator_decisions():
    trial = dict(a=dict(impressions=30000, clicks=2400, completed=1520),
                 b=dict(impressions=30000, clicks=3150, completed=1160))
    for metric, pick in [("completed", "A"), ("clicks", "B")]:
        out = run("creator_compare", metric=metric, **trial)
        assert out == client.post(WEB + "creator/compare", json=dict(metric=metric, **trial)).json()
        assert out["pick"] == pick
    file = PUBLIC / "creator-demo.csv"
    for days in [7, 30]:
        data = dict(days=days, target=10000)
        assert run("creator_forecast", file_path=str(file), **data) == client.post(
            WEB + "creator/forecast", files={"file": file.read_bytes()}, data=data).json()
    text = dict(a="16GB 显存", b="提速 3 倍", script="实测仅需 16GB 显存。")
    check = run("creator_preflight", **text)
    assert check == client.post(WEB + "creator/preflight", data=text).json()
    assert check["b"]["unmatched"] and not check["a"]["unmatched"]


def test_receipt_shared_with_web_and_retested(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "local.sqlite3")
    now = 1750000000
    monkeypatch.setattr(creator_ledger, "time", SimpleNamespace(time=lambda: now))
    plan = dict(platform="B站", account="模拟", format="视频", audience="老粉", trial_id="01",
                factor="title", metric="completed", method="编辑", a="显存", b="量化",
                pick="A", randomized_single_change=True)
    receipt = run("creator_lock", **plan)
    key = receipt["lock_id"]
    run("creator_lock", **{**plan, "pick": "B"}, error=True)
    assert client.get(WEB + "creator/ledger").json()["items"][0]["lock_id"] == key
    template = run("creator_template", lock_id=key)["csv"]
    file = tmp_path / "results.csv"
    file.write_text(template.splitlines()[0] + "\n" + key +
                    f",post,{now+1},{now+1+7*86400},1000,500,400,300,100,,1000,410,360,300,210,\n")
    run("creator_import", file_path=str(file), error=True)
    now += 8 * 86400
    assert run("creator_import", file_path=str(file))["added"] == 1
    assert run("creator_import", file_path=str(file))["unchanged"] == 1
    assert len(run("creator_failures")["cases"]) == 1
    before = run("creator_dashboard")
    quote = "16GB 显存实测"
    replies = iter([{"text": quote}, {"pick": 2}, {"pick": 1}])

    async def fake(self, system, user, image_data_urls):
        return {**next(replies), "reason": "具体", "quote": quote}, {}

    monkeypatch.setattr(ModelClient, "_request_json", fake)
    provider = {"chat_model": "mock", "base_url": "http://localhost/v1"}
    result = run("creator_revise", lock_id=key, script=quote + "。", provider=provider)
    assert result["pick"] == "B"
    assert run("creator_dashboard") == before


def test_bad_input_does_not_echo_provider_key():
    message = run("creator_vision", error=True, provider={"api_key": "do-not-echo"})
    assert "do-not-echo" not in message

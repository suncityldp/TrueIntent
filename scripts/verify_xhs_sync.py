"""Exercise actual plugin, project MCP and Skill entry points using isolated data and local scripted model replies."""

import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".agents/plugins/trueintent"
SKILL = ROOT / ".agents/skills/trueintent"
TOOL = "trueintent_creator_preflight"
PLATFORM = "xiaohongshu"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def dump(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


@contextmanager
def fixtures():
    calls = []
    issues = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                assert self.path == "/v1/chat/completions"
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert (
                    set(req) == {"messages", "temperature", "model"}
                    and req["model"] == "local-script"
                )
                content = req["messages"][-1]["content"]
                if isinstance(content, list):
                    content = content[0]["text"]
                p = json.loads(content.splitlines()[-1])
                if "options" in p:
                    kind = "compare"
                    pick = next(
                        (
                            i
                            for i, o in enumerate(p["options"], 1)
                            if "设置在哪" in o["title"]
                        ),
                        0,
                    )
                    result = {"pick": pick, "reason": "明确标出设置入口"}
                elif "card" in p:
                    kind = "card"
                    assert not {"objective", "body", "goal", "pages"} & p.keys()
                    assert "先核对设置" not in content
                    result = {
                        "decision": "open",
                        "expectation": "找到操作",
                        "hesitation": "适合我吗",
                        "reason": "想知道具体步骤",
                        "quote": p["card"]["title"],
                    }
                elif "last" in p:
                    kind = "page"
                    result = {
                        "decision": "finish" if p["last"] else "continue",
                        "quote": p.get("text", "")[:10],
                        "reason": "看清楚了",
                        "retelling": "检查设置",
                        "action": "收藏",
                    }
                elif "reaction" in p:
                    kind = "quick-answer"
                    result = {
                        "verdict": "met",
                        "quote": p["body"][:12],
                        "reason": "看到操作",
                        "title": "先检查设置",
                        "cover_text": "排查重复操作",
                        "opening": "先核对设置",
                    }
                else:
                    kind = "quick-card"
                    assert "body" not in p and "goal" not in p
                    result = {"expectation": "找到操作", "hesitation": "适合我吗"}
                calls.append(kind)
                raw = json.dumps(
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": json.dumps(result, ensure_ascii=False),
                                }
                            }
                        ]
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except (ValueError, TypeError, KeyError, IndexError, AssertionError) as exc:
                issues.append(repr(exc))
                self.send_error(400)

    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            yield (
                {
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                    "chat_model": "local-script",
                    "call_budget": 42,
                },
                calls,
                issues,
            )
        finally:
            server.shutdown()
            t.join()


def exercise(kind, out, plugin=PLUGIN):
    (ROOT / ".tmp").mkdir(exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=ROOT / ".tmp", prefix="xhs-sync-") as tmp,
        fixtures() as (provider, calls, issues),
    ):
        tmp = Path(tmp)
        env = dict(
            os.environ,
            TRUEINTENT_DB=str(tmp / "audit.sqlite3"),
            TEMP=str(tmp),
            TMP=str(tmp),
            PYTHONUTF8="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        env.pop("TRUEINTENT_PYTHON", None)
        env.pop("PYTHONPATH", None)
        env["PATH"] = os.pathsep.join(
            s for s in env["PATH"].split(os.pathsep) if ".tmp" not in s
        )
        py = shutil.which("python", path=env["PATH"]) or sys.executable
        docs = (SKILL / "references/xhs.md").read_text("utf8")
        sample, plan, lock = [
            json.loads(r)
            for r in re.findall(r"\x60{3}json\n(.*?)\n\x60{3}", docs, re.DOTALL)
        ]
        if kind == "plugin":
            manifest = read(plugin / ".codex-plugin/plugin.json")
            bundled = plugin / manifest["skills"] / "trueintent"
            for f in SKILL.rglob("*.md"):
                assert (bundled / f.relative_to(SKILL)).read_bytes() == f.read_bytes()
            spec = read(plugin / manifest["mcpServers"])["mcpServers"]["trueintent"]
            env.update(spec.get("env", {}))
            command = [
                shutil.which(spec["command"], path=env["PATH"]) or py,
                *spec["args"],
            ]
        elif kind == "mcp":
            import tomllib

            config = tomllib.loads((ROOT / ".codex/config.toml").read_text())[
                "mcp_servers"
            ]["trueintent"]
            command = [
                shutil.which(config["command"], path=env["PATH"]) or py,
                *config["args"],
            ]
        elif kind == "skill":
            assert "python scripts/start_mcp.py --xhs -" in (
                SKILL / "SKILL.md"
            ).read_text("utf8")
            command = [py, "scripts/start_mcp.py", "--xhs", "-"]
        else:
            raise ValueError(kind)
        checks = []

        def run(payload):
            p = subprocess.run(
                command,
                input=payload,
                env=env,
                cwd=ROOT,
                encoding="utf8",
                capture_output=True,
                timeout=75,
                check=False,
            )
            assert "MUST_STAY_PRIVATE" not in p.stdout + p.stderr
            return p

        def rpc(pairs):
            req = [
                {"jsonrpc": "2.0", "id": k + 1, "method": m, "params": v}
                for k, (m, v) in enumerate(pairs)
            ]
            p = run("".join(json.dumps(r) + "\n" for r in req))
            assert p.returncode == 0, p.stderr[-500:]
            rows = [json.loads(s) for s in p.stdout.splitlines()]
            assert [r["id"] for r in rows] == [r["id"] for r in req]
            return [r["result"] for r in rows]

        def call(action="", fail=False, **kw):
            msg = dict(platform=PLATFORM, **kw)
            if action:
                msg["action"] = action
            if kind == "skill":
                res = run(json.dumps(msg))
                error = res.returncode != 0
                text = res.stderr if error else res.stdout
            else:
                result = rpc([("tools/call", {"name": TOOL, "arguments": msg})])[0]
                error = result["isError"]
                text = result["content"][0]["text"]
            assert error == fail, (action, fail, text[:350], issues)
            checks.append((action or "diagnosis") + (" rejected" if fail else ""))
            return text if fail else json.loads(text)

        if kind != "skill":
            _hello, listing = rpc([("initialize", {}), ("tools/list", {})])
            ts = listing["tools"]
            assert len(ts) == 38
            schema = next(t for t in ts if t["name"] == TOOL)["inputSchema"]
            assert "panel_run" in str(schema) and "outcome_import" in str(schema)
            checks.append("initialize + 38 tools")
        assert len(call("catalog")["goals"]) == 14
        note = {k: v for k, v in sample.items() if k != "platform"}
        report = call(**note)
        assert (
            report["decision"]["state"] == "verify"
            and "336" in report["decision"]["first"]
        )
        compared = call(
            "compare_edits",
            a=note,
            b={**note, "title": "双人陶艺多少钱？", "body": "体验包含泥料与烧制。"},
        )
        assert compared["lost"] and compared["gone"]
        image = tmp / "test.png"
        Image.new("RGB", (160, 200), "white").save(image)
        call("inspect_image", file_path=str(image), redacted=False, fail=True)
        assert (
            call("inspect_image", file_path=str(image), redacted=True)["width"] == 160
        )
        data = plan["data"]
        data["b"]["title"] = "设置在哪？"
        data["provider"] = provider
        est = call("panel_estimate", data=data)
        assert est["max_calls"] == 32 and est["budget_ok"] and not calls
        payload = dict(data, consent=True, fingerprint=est["fingerprint"])
        call("panel_run", data=dict(payload, consent=False), fail=True)
        call("panel_run", data=dict(payload, personas=["另一位"]), fail=True)
        call(
            "panel_run", data={"provider": {"api_key": "MUST_STAY_PRIVATE"}}, fail=True
        )
        assert not calls
        result = call("panel_run", data=payload)
        assert (
            not issues
            and len(calls) == 32
            and result["pick"] == "B"
            and result["summary"]["valid"] == 2
        ), (issues, calls, result.get("reason"))
        assert all(len(r["cross"]) == 4 for r in result["results"])
        quick = {
            "provider": provider,
            "note": {
                "title": data["a"]["title"],
                "body": data["a"]["body"],
                "brief": {"objective": "save"},
            },
            "consent": True,
        }
        assert (
            call("reader", data=quick)["model"] == "local-script" and len(calls) == 34
        )
        picture = {"file_path": str(image), "page": 1, "redacted": True}
        vision = {
            "provider": dict(provider, enable_vision=True),
            "mode": "natural",
            "a": dict(data["a"], pages=[]),
            "personas": ["读者甲"],
        }
        vis = call("panel_estimate", data=vision, images=[picture])
        assert vis["max_images"] == 1
        natural = call(
            "panel_run",
            images=[picture],
            data=dict(vision, consent=True, fingerprint=vis["fingerprint"]),
        )
        assert natural["images"] == 1 and natural["calls"] == 2
        call("outcome_lock", data=lock["data"], fail=True)
        saved = call("outcome_lock", data=dict(lock["data"], confirmed=True))
        oid = saved["id"]
        assert "body" not in saved["plan"]["a"]
        csv_text = call("outcome_template", id=oid)["csv"]
        rec = {
            "id": oid,
            "post_id": "demo-a",
            "source": "合成数据",
            "published_at": 1700000000,
            "window_end": 1700604800,
            "a": {"base": 1000},
            "complete": False,
        }
        call("outcome_record", data=rec, confirmed=False, fail=True)
        partial = call("outcome_record", data=rec, confirmed=True)
        assert partial["outcome"]["status"] == "incomplete"
        row = next(csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff"))))
        row.update(
            {k: rec[k] for k in ("post_id", "source", "published_at", "window_end")}
        )
        row.update(a_base=1000, a_actions=80, complete=1, disjoint=0)
        f = tmp / "filled.csv"
        with f.open("w", encoding="utf8", newline="") as fp:
            writer = csv.DictWriter(fp, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
        filled = call("outcome_import", id=oid, file_path=str(f), confirmed=True)
        assert (
            filled["outcome"]["primary"]["rate_a"] == 80
            and not filled["outcome"]["winner"]
        )
        assert len(call("outcome_history", id=oid)["events"]) == 2
        assert call("outcome_dashboard")["groups"]
        retest = dict(
            lock["data"],
            mode="random",
            randomized=True,
            parent_id=oid,
            confirmed=True,
            factor="title",
            denominator="assigned",
            b=dict(lock["data"]["a"], title="周末陶艺，双人怎么约？"),
        )
        assert call("outcome_lock", data=retest)["plan"]["parent_id"] == oid
        assert (tmp / "audit.sqlite3").is_file() and not issues
        dump(
            out / (kind + ".json"),
            {
                "entry": kind,
                "command": command,
                "checks": checks,
                "scripted_requests": calls,
                "price": report["decision"],
                "panel": result["summary"],
                "history": 2,
                "rate": 80,
                "linked": True,
            },
        )
        print(kind, len(checks), "checks", len(calls), "scripted calls", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("kind", choices=["plugin", "mcp", "skill"])
    parser.add_argument("--plugin", type=Path, default=PLUGIN)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    exercise(args.kind, args.out, args.plugin)

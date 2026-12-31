"""Exercise the stdio MCP protocol, including a tampered input and original v2 schema."""

import json
import os
import subprocess
import sys

from trueintent.offer_check import OfferRequest, assess, fixture_request
from trueintent.scan_v2 import ScanV2


def test_stdin_exchange():
    name = "trueintent_scan_promo_compliance"
    request = fixture_request(
        "会员价399元，非会员价499元", [{"profile": "100", "amount_fen": 41900}]
    )
    bad = {**request, "source_ref": "page?token=not-for-logs"}
    messages = [{"jsonrpc": "2.0", "id": 0, "method": "tools/list"}]
    for i, data in enumerate(
        [{"copy_text": request["copy_text"]}, request, bad], start=1
    ):
        messages.append(
            {
                "jsonrpc": "2.0",
                "id": i,
                "method": "tools/call",
                "params": {"name": name, "arguments": data},
            }
        )
    proc = subprocess.run(
        [sys.executable, "-m", "trueintent.mcp_server"],
        input="".join(json.dumps(m) + "\n" for m in messages),
        check=True,
        text=True,
        capture_output=True,
        timeout=30,
        encoding="utf8",
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    assert "not-for-logs" not in proc.stdout + proc.stderr
    listing, preview, answer, error = [
        json.loads(line)["result"] for line in proc.stdout.splitlines() if line
    ]
    spec = next(item for item in listing["tools"] if item["name"] == name)[
        "inputSchema"
    ]
    for model in (ScanV2, OfferRequest):
        for key, value in model.model_json_schema()["$defs"].items():
            assert spec["$defs"][key] == value
    plan = json.loads(preview["content"][0]["text"])
    assert plan["promised_by_profile"]["100"] == 39900 and "decision" not in plan
    report = json.loads(answer["content"][0]["text"])
    assert report == assess(request)
    assert report["worst_gap_fen"] == 2000 and len(report["missing"]) == 7
    assert error["isError"]

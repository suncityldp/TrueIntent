"""Run the offline acceptance recording, request capture, export and reconciliation."""

import asyncio
import base64
import csv
import hashlib
import json
import platform
import shutil
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from trueintent import journey_business as jb
from trueintent import journey_demo as demo
from trueintent import journey_funnel as jf
from trueintent import journey_report, storage
from trueintent.mobile_ingest import extract_frames_from_video_bytes

OUT = Path("reports/journey-v090")
OUT.mkdir(exist_ok=True, parents=True)
requests = []


class LocalJudge(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system, user = body["messages"]
        text, image = user["content"]
        data = json.loads(text["text"])
        step = data["当前正在经历的步骤"]["当前步序号"]
        pid = data["消费者"]["id"]
        sha = hashlib.sha256(
            base64.b64decode(image["image_url"]["url"].split(",")[1])
        ).hexdigest()
        assert "预计流程总步数" not in text["text"] and "scenario" not in text["text"]
        requests.append(
            dict(
                persona=pid,
                step=step,
                system=system["content"],
                user=data,
                image_sha256=sha,
            )
        )
        answer = demo.fixture()["responses"]["A"][step - 1][int(pid[1:])]
        raw = json.dumps(
            {
                "model": "local-http-fixture-v1",
                "choices": [{"message": {"content": json.dumps(answer)}}],
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)


def write(name, obj):
    (OUT / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )


async def main():
    start = time.perf_counter()
    a, b = demo.draft("A"), demo.draft("B")
    if shutil.which("ffmpeg"):
        t = time.perf_counter()
        frames = extract_frames_from_video_bytes(
            (demo.ROOT / "recording.mp4").read_bytes()
        )
        elapsed = time.perf_counter() - t
        times = [m["timestamp_ms"] for m in frames["candidates"]]
        for draft in (a, b):
            for i, s in enumerate(draft["steps"]):
                if draft is b and not i:
                    continue
                frame = frames["candidates"][times.index(s["timestamp_ms"])]
                for key in ("material_id", "frame_id", "source_id", "width", "height"):
                    s[key] = frame[key]
        trace = dict(
            extraction_seconds=elapsed,
            decoded=len(times),
            retained=frames["kept_count"],
            selected=[2000, 11000, 23000],
        )
    else:
        trace = dict(source="static fallback")
    perf = dict(
        duration_s=25,
        resolution="540x960",
        personas=6,
        steps=3,
        platform=platform.platform(),
        python=platform.python_version(),
        **trace,
    )
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalJudge) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        req = jf.JourneyFunnelRequest.model_validate(a)
        req.provider = jf.Provider(
            chat_model="local-http-fixture",
            base_url=f"http://127.0.0.1:{server.server_port}/v1",
            enable_vision=True,
        )
        report = await jf.run_journey_funnel(req, save=False)
        server.shutdown()
    perf.update(
        total_seconds=time.perf_counter() - start,
        calls=len(requests),
        ocr_calls=0,
        retries=sum(len(e["attempts"]) - 1 for e in report["snapshot"]["events"]),
        cache_hits=sum(e["cache_hit"] for e in report["snapshot"]["events"]),
    )
    assert len(requests) == 18 and all(
        r["image_sha256"] == report["steps"][r["step"] - 1]["image_hash"]
        for r in requests
    )
    write("performance.json", perf)
    write("wire.json", requests)

    def spec(d, id):
        return dict(id=id, name=d["journey_name"], steps=d["steps"])

    req = jf.JourneyCompareRequest(
        journey_a=spec(a, "A"),
        journey_b=spec(b, "B"),
        personas=a["personas"],
        report_schema_version=2,
        target_step_id="ac-1",
        factor="资格",
    )
    result = await demo.execute(req)
    repeated = await demo.execute(req)
    assert (
        result["snapshot_id"] == repeated["snapshot_id"]
        and result["comparison"] == repeated["comparison"]
    )
    assert result["comparison"]["metrics"]["mae"]["value"] == 500
    assert (
        round(result["comparison"]["terminal_completion_diff_b_minus_a_pp"], 2) == 16.67
    )
    write("recording.json", result)
    (OUT / "recording.md").write_text(journey_report.markdown(result), encoding="utf-8")
    now = datetime.now(timezone.utc)
    bindings = []
    results = []
    with (demo.ROOT / "outcomes.csv").open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            v = row["variant_id"]
            r = result["journey_" + v.lower()]
            plan = jb.Plan(
                campaign_id="synthetic",
                experiment_id="trial",
                variant_id=v,
                sku_id="AC-15",
                audience_id="no-device",
                measurement_start=now + timedelta(days=1),
                measurement_end=now + timedelta(days=2),
            )
            binding = jb.bind(r, plan, now=now)
            bindings.append(binding)
            results.append(
                dict(
                    row,
                    id=binding["id"],
                    binding_id=binding["binding_id"],
                    snapshot_id=r["snapshot_id"],
                    observed_at=(now + timedelta(days=3)).isoformat(),
                )
            )
    write("bindings.json", bindings)
    write("outcomes.json", results)
    write("reconciled.json", jb.reconcile(bindings, results))
    print(json.dumps(perf))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        storage.DB_PATH = Path(tmp) / "demo.db"
        asyncio.run(main())

"""F07. No network access, mocks or cache lookups in the timed path."""

import json
import sys
import time
from io import BytesIO
from pathlib import Path

import numpy as np
import psutil
from PIL import Image, ImageDraw, ImageFont
from trueintent import ocr_local as ocr


def frame():
    path = next(
        p
        for p in [
            Path("C:/Windows/Fonts/msyh.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        ]
        if p.exists()
    )
    im = Image.new("RGB", (720, 380), "white")
    draw = ImageDraw.Draw(im)
    draw.text(
        (60, 36), "到手价 2999 元", font=ImageFont.truetype(str(path), 72), fill="black"
    )
    draw.text(
        (64, 175),
        "仅限指定地区",
        font=ImageFont.truetype(str(path), 43),
        fill="#383838",
    )
    draw.text(
        (65, 300),
        "TEST-13800001111",
        font=ImageFont.truetype(str(path), 32),
        fill="black",
    )
    return im


def run(out):
    from fastapi.testclient import TestClient
    from trueintent import mobile_ingest as mob
    from trueintent import storage
    from trueintent.api import app

    im = frame()
    src = mob._save_normalized_frame(im, "sample.jpg")
    client = TestClient(app)
    result = client.post(
        "/api/materials/redact",
        json={
            "material_id": src["material_id"],
            "regions": [{"role": "private", "bbox_norm": [0, 0.74, 1, 0.26]}],
        },
    )
    assert result.status_code == 200, result.text
    ref = result.json()
    key = ref["material_id"]
    image = storage.get_material_raw(key)[0]
    assert Image.open(BytesIO(image)).getpixel((119, 325)) == (0, 0, 0)
    assert storage.get_material_raw(src["material_id"]) is None
    times = []
    memory = []
    failed = 0
    for _ in range(31):
        t = time.perf_counter()
        result = ocr.predict(image, 0, None)
        times.append(1000 * (time.perf_counter() - t))
        process = psutil.Process(ocr._worker.pid)
        memory.append(
            sum(
                p.memory_info().rss
                for p in [process, *process.children(recursive=True)]
            )
        )
        text = "".join(b["text"] for b in result.get("boxes", []))
        failed += int(
            not all(k in text for k in ("到手价", "2999", "仅限")) or "1380" in text
        )
    stats = {
        "status": "passed" if not failed else "failed",
        "environment": ocr.status(),
        "resolution": list(im.size),
        "cold_ms": times[0],
        "warm_n": 30,
        "p50_ms": float(np.median(times[1:])),
        "p95_ms": float(np.percentile(times[1:], 95)),
        "peak_worker_bytes": max(memory),
        "failed": failed,
        "example": result,
    }
    (out / "ocr.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf8"
    )
    assert not failed, result
    req = {
        "material_id": key,
        "reviewed": True,
        "sha256": ref["sha256"],
        "viewport_height": 170,
        "offset_ms": 2000,
        "frame_id": "f1",
    }
    url = "/api/materials/ocr-local"
    r = client.post(url, json=req).json()
    assert r["status"] == "recognized" and len(r["boxes"]) >= 2, r
    assert all(
        len(b["quad"]) == 4 and all(0 <= n <= 1 for pt in b["normalized"] for n in pt)
        for b in r["boxes"]
    )
    change = dict(req, corrections={"1": "仅限指定地区用户"}, links=[[0, 1]])
    edited = client.post(url, json=change).json()
    assert (
        edited["revision"] == 1
        and edited["history"][0]["texts"][1] == r["boxes"][1]["text"]
    )
    assert client.post(url, json=change).status_code == 409
    assert (
        client.post(
            url, json=dict(change, revision=1, corrections={"1": r["boxes"][1]["text"]})
        ).json()["revision"]
        == 2
    )
    # E2E-3. Use the reviewed pixels and corrected OCR, never a second inference service.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/tests"))
    from test_journey_v092 import FixedAnswers, fixture
    from test_journey_v092 import run as simulate
    from trueintent import journey_business, journey_report

    first = " ".join(b["text"] for b in r["boxes"])
    for disclosed in [False, True]:
        data = fixture(disclosed=disclosed)
        data["provider"] = {
            "chat_model": "offline",
            "base_url": "http://localhost/v1",
            "enable_vision": True,
        }
        data["steps"][0].update(
            material_id=key, visible_summary=first, text_source="ocr", reviewed=True
        )
        fixed = FixedAnswers([2999] * 4)
        report = simulate(data, client=fixed)
        assert len(fixed.messages) == 8 and first not in json.dumps(
            fixed.messages, ensure_ascii=False
        )
        features = journey_business.features(report)
        assert features["unseen_condition_count"] == int(not disclosed) and features[
            "late_condition_count"
        ] == int(disclosed), features
        assert (
            journey_business.features(journey_report.replay(report)) == features
            and len(fixed.messages) == 8
        )
        data["steps"][0]["reading_mode"] = "assisted"
        assisted = FixedAnswers([2999] * 4)
        simulate(data, client=assisted)
        assert first in json.dumps(assisted.messages, ensure_ascii=False)
    # F04. Keep the same pixels while testing tile offsets and the inverse rotation.
    cropped = Image.open(BytesIO(image)).convert("RGB").crop((0, 162, 720, 254))
    long_frame = Image.new("RGB", (720, 1670), "white")
    for top in (240, 1140):
        long_frame.paste(cropped, (0, top))

    def detect(img, rotation):
        stream = BytesIO()
        img.save(stream, format="PNG")
        result = ocr.predict(stream.getvalue(), rotation, None)
        return [row for row in result["boxes"] if "仅限" in row["text"]]

    upright = detect(long_frame, 0)
    turned = detect(long_frame.transpose(Image.Transpose.ROTATE_90), 90)
    assert len(upright) == len(turned) == 2, (upright, turned)
    for normal, rotated in zip(
        upright, sorted(turned, key=lambda r: r["bounds"][0]), strict=True
    ):
        for (x, y), (rx, ry) in zip(normal["quad"], rotated["quad"], strict=True):
            assert max(abs(y - rx), abs(720 - x - ry)) <= 2
    appearances = []
    blank = Image.new("RGB", cropped.size, "white")
    for idx, frame_img in enumerate((blank, cropped, blank)):
        if detect(frame_img, 0):
            appearances.append({"frame": idx, "offset_ms": idx * 80})
    assert appearances == [{"frame": 1, "offset_ms": 80}]
    (out / "ocr-geometry.json").write_text(
        json.dumps({"upright": upright, "rotated": turned, "observed": appearances}),
        encoding="utf8",
    )
    assert ocr.predict(b"bad image", 0, None)["reason"] == "invalid_image"
    assert ocr.predict(image, 0, None, timeout=0.00001)["reason"] == "timeout"
    newer = client.post(
        "/api/materials/redact",
        json={
            "material_id": key,
            "regions": [{"bbox_norm": [0, 0.35, 1, 0.38], "role": "private"}],
        },
    ).json()
    assert client.post(url, json=req).status_code == 404
    assert client.get("/api/materials/images/" + key + "/raw").status_code == 404
    client.delete("/api/materials/images/" + newer["material_id"])
    with storage.connect() as db:
        assert not db.execute(
            "SELECT 1 FROM ocr_cache WHERE material_id=?", (key,)
        ).fetchone()
    assert storage.get_material_raw(newer["material_id"]) is None
    print("F06 F07", times[0], np.median(times[1:]), failed)


if __name__ == "__main__":
    run(Path(sys.argv[1]))

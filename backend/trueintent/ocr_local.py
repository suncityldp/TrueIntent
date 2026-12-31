"""Local-only, versioned OCR on reviewed pixels. Audit text never enters the journey prompt."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from importlib import metadata
from io import BytesIO
from statistics import median
from typing import Literal

import numpy as np
from fastapi import APIRouter, HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from . import storage

router = APIRouter(prefix="/api/materials")
VERSION = "ppocr4-cpu-tile1280-v1"
FILES = {
    "ch_PP-OCRv4_det_infer.onnx": "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
    "ch_PP-OCRv4_rec_infer.onnx": "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b",
    "ch_ppocr_mobile_v2.0_cls_infer.onnx": "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
}
_lock = threading.Lock()
_worker = None


@router.get("/ocr-local/status")
def status():
    reason = None
    try:
        dist = metadata.distribution("rapidocr-onnxruntime")
        if dist.version != "1.4.4" or metadata.version("onnxruntime") != "1.23.2":
            reason = "version_mismatch"
        for name, expected in FILES.items():
            path = dist.locate_file("rapidocr_onnxruntime/models/" + name)
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                reason = "invalid_model"
    except (OSError, metadata.PackageNotFoundError):
        reason = "not_installed"
    return {
        "available": not reason,
        "reason": reason,
        "model_version": VERSION,
        "model_sha256": FILES,
        "host": "工作台服务端 CPU",
        "fallback": "本次未识别，可人工标框",
    }


class Audit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_id: str = Field(min_length=1, max_length=80)
    reviewed: StrictBool
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    viewport_height: int | None = Field(default=None, gt=0, strict=True)
    scroll_origin: int = Field(default=0, ge=0, strict=True)
    frame_id: str | None = None
    offset_ms: int | None = Field(default=None, ge=0, strict=True)
    rotation: Literal[0, 90, 180, 270] = 0
    crop: tuple[int, int, int, int] | None = None
    revision: int = Field(default=0, ge=0, strict=True)
    corrections: dict[int, str] = Field(default_factory=dict, max_length=100)
    links: list[tuple[int, int]] = Field(default_factory=list, max_length=100)


def salience(benefit_height, condition_height, benefit_contrast, condition_contrast):
    if not all(
        x and math.isfinite(x) and x > 0
        for x in [
            benefit_height,
            condition_height,
            benefit_contrast,
            condition_contrast,
        ]
    ):
        return None
    return (condition_height * condition_contrast) / (benefit_height * benefit_contrast)


def visibility(top, bottom, origin, height):
    if not height:
        return "unknown"
    if top >= origin + height or bottom <= origin:
        return "outside"
    if top < origin or bottom > origin + height:
        return "partial"
    return "visible"


def contrast(image, bounds):
    # Use only flat, high-confidence backgrounds. A gradient gives no estimate.
    x, y, r, b = bounds
    patch = (
        np.asarray(
            image.crop(
                (
                    max(0, x - 4),
                    max(0, y - 4),
                    min(image.width, r + 4),
                    min(image.height, b + 4),
                )
            ).convert("RGB"),
            dtype=np.float32,
        )
        / 255
    )
    if min(patch.shape[:2]) < 8 or max(patch.shape[:2]) > 5000:
        return None
    lum = np.where(
        patch <= 0.04045, patch / 12.92, ((patch + 0.055) / 1.055) ** 2.4
    ) @ np.array([0.2126, 0.7152, 0.0722])
    border = np.concatenate([lum[:2].ravel(), lum[-2:].ravel(), lum[:, 0], lum[:, -1]])
    if np.std(border) > 0.04:
        return None
    bg = float(np.median(border))
    delta = np.abs(lum - bg)
    ink = lum[delta > max(0.025, float(np.quantile(delta, 0.95)) * 0.65)]
    if not 0.015 < ink.size / patch.shape[0] / patch.shape[1] < 0.65:
        return None
    fg = float(np.median(ink))
    return (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05)


def inverse(x, y, w, h, rotation):
    return {0: (x, y), 90: (y, h - x), 180: (w - x, h - y), 270: (w - y, x)}[rotation]


def unique_boxes(rows):
    kept = []
    for box in sorted(rows, key=lambda b: -b["confidence"]):
        x, y, r, b = box["bounds"]
        for old in kept:
            if old["text"] != box["text"]:
                continue
            X, Y, R, B = old["bounds"]
            overlap = max(0, min(R, r) - max(x, X)) * max(0, min(B, b) - max(y, Y))
            if overlap > 0.6 * min((R - X) * (B - Y), (r - x) * (b - y)):
                break
        else:
            kept.append(box)
    return sorted(kept, key=lambda b: (b["bounds"][1], b["bounds"][0]))


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1, use_cuda=False)


def recognize(data, rotation=0, crop=None):
    with Image.open(BytesIO(data)) as src:
        if (
            src.format not in ("JPEG", "PNG", "WEBP")
            or src.width * src.height > 24_000_000
            or getattr(src, "n_frames", 1) != 1
        ):
            raise ValueError("invalid_image")
        image = ImageOps.exif_transpose(src).convert("RGB")
    x0, y0, r, b = crop or (0, 0, *image.size)
    if not (0 <= x0 < r <= image.width and 0 <= y0 < b <= image.height):
        raise ValueError("invalid_crop")
    work = image.crop((x0, y0, r, b)).rotate(-rotation, expand=True)
    if work.width > 4096 or work.height > 32000:
        raise ValueError("image_too_large")
    rows = []
    for start in range(0, work.height, 1120):
        tile = work.crop((0, start, work.width, min(work.height, start + 1280)))
        result, _ = engine()(np.asarray(tile)[:, :, ::-1].copy())
        for points, text, score in result or []:
            mapped = [
                inverse(x, y + start, r - x0, b - y0, rotation) for x, y in points
            ]
            quad = [
                [min(image.width, max(0, x + x0)), min(image.height, max(0, y + y0))]
                for x, y in mapped
            ]
            xs, ys = zip(*quad)
            bounds = [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))]
            if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
                continue
            h = median([math.dist(points[i], points[j]) for i, j in [(0, 3), (1, 2)]])
            rows.append(
                {
                    "text": text,
                    "confidence": float(score),
                    "quad": quad,
                    "normalized": [
                        [x / image.width, y / image.height] for x, y in quad
                    ],
                    "bounds": bounds,
                    "height_px": h,
                    "contrast": contrast(image, bounds),
                    "contrast_method": "linear-srgb-border-ink-median-v1",
                    "revision": 0,
                }
            )
        if start + 1280 >= work.height:
            break
    return {"width": image.width, "height": image.height, "boxes": unique_boxes(rows)}


def worker_main():
    import base64

    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            raise PermissionError("OCR worker is offline")

    sys.addaudithook(offline)

    for line in sys.stdin.buffer:
        try:
            params = json.loads(line)
            result = recognize(
                base64.b64decode(params["image"]), params["rotation"], params["crop"]
            )
        except (ValueError, OSError, Image.DecompressionBombError):
            result = {"reason": "invalid_image"}
        except Exception:  # noqa: BLE001 - isolate native engine errors without exposing pixel data
            result = {"reason": "inference_failed"}
        print(json.dumps(result, ensure_ascii=True, allow_nan=False), flush=True)
        del params, result, line


def predict(data, rotation, crop, timeout=30):
    import base64

    global _worker
    payload = (
        json.dumps(
            {
                "image": base64.b64encode(data).decode(),
                "rotation": rotation,
                "crop": crop,
            }
        ).encode()
        + b"\n"
    )
    with _lock, ThreadPoolExecutor(max_workers=1) as pool:
        if not _worker or _worker.poll() is not None:
            _worker = subprocess.Popen(
                [sys.executable, "-m", "trueintent.ocr_local"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

        def communicate():
            _worker.stdin.write(payload)
            _worker.stdin.flush()
            return json.loads(_worker.stdout.readline())

        try:
            return pool.submit(communicate).result(timeout)
        except (TimeoutError, OSError, ValueError) as exc:
            if os.name == "nt" and _worker.poll() is None:
                # Windows venv launchers own a second interpreter holding the pipe.
                import psutil

                try:
                    for child in psutil.Process(_worker.pid).children(recursive=True):
                        child.kill()
                except psutil.NoSuchProcess:
                    pass
            _worker.kill()
            _worker.wait()
            return {
                "reason": "timeout"
                if isinstance(exc, TimeoutError)
                else "inference_failed"
            }


def link_boxes(rows, links):
    benefits = [
        i for i, r in enumerate(rows) if re.search("到手|全包|低至|免费", r["text"])
    ]
    conditions = [
        i
        for i, r in enumerate(rows)
        if re.search("仅|不含|另付|另收|除外|需交", r["text"])
    ]
    candidates = [(i, j) for i in benefits for j in conditions if i != j]
    if not links and len(candidates) == 1:
        i, j = candidates[0]
        a, b = rows[i], rows[j]
        if (
            min(a["confidence"], b["confidence"]) >= 0.85
            and abs(a["bounds"][1] - b["bounds"][1]) < 4 * a["height_px"]
            and max(a["bounds"][0], b["bounds"][0])
            < min(a["bounds"][2], b["bounds"][2])
        ):
            links = candidates
    pairs = []
    for i, j in links:
        if i == j or min(i, j) < 0 or max(i, j) >= len(rows):
            raise HTTPException(422, "invalid_link")
        a, b = rows[i], rows[j]
        s = salience(a["height_px"], b["height_px"], a["contrast"], b["contrast"])
        pairs.append(
            {
                "benefit": i,
                "condition": j,
                "score": s,
                "code": "visually_buried_condition"
                if s is not None and s < 0.12
                else None,
                "review_required": True,
            }
        )
    return candidates, pairs


def retire(material_id, state="deleted"):
    from .journey_privacy import retire_derivatives

    with storage.connect() as db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("DELETE FROM ocr_cache WHERE material_id=?", (material_id,))
        if db.execute(
            "DELETE FROM material_extractions WHERE id=?", (material_id,)
        ).rowcount:
            db.execute(
                "INSERT OR REPLACE INTO material_status VALUES (?,?,?)",
                (material_id, state, datetime.now(UTC).isoformat()),
            )
            retire_derivatives(
                db, material_id, state, storage.DB_PATH.parent / "host_vision_cache"
            )


def expire():
    days = int(os.getenv("TRUEINTENT_MATERIAL_TTL_DAYS", "0"))
    if days > 0:
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with storage.connect() as db:
            ids = db.execute(
                "SELECT id FROM material_extractions WHERE created_at<?", (cutoff,)
            ).fetchall()
        for (key,) in ids:
            retire(key, "expired")


@router.delete("/images/{material_id}")
def delete_material(material_id: str):
    retire(material_id)
    return {"state": "deleted"}


@router.post("/ocr-local")
def audit(req: Audit):
    if not req.reviewed:
        raise HTTPException(422, "confirm_redaction")
    record = storage.get_material(req.material_id)
    if not record:
        raise HTTPException(404, "material_removed")
    if req.sha256 != record["sha256"]:
        raise HTTPException(409, "stale_material")
    if record["model_id"] != "redacted":
        raise HTTPException(422, "redacted_derivative_required")
    key = hashlib.sha256(
        (
            VERSION + req.model_dump_json(exclude={"links", "corrections", "revision"})
        ).encode()
    ).hexdigest()
    with storage.connect() as db:
        row = db.execute(
            "SELECT revision,payload FROM ocr_cache WHERE key=?", (key,)
        ).fetchone()
    revision = row[0] if row else 0
    if row:
        result = json.loads(row[1])
    else:
        state = status()
        if not state["available"]:
            return dict(state, status="not_recognized")
        raw = storage.get_material_raw(req.material_id)
        if not raw:
            raise HTTPException(409, "stale_material")
        result = predict(raw[0], req.rotation, req.crop)
        if "reason" in result:
            return dict(
                result, status="not_recognized", fallback="本次未识别，可人工标框"
            )
        result.update(
            status="recognized",
            model_version=VERSION,
            history=[],
            material=req.model_dump(exclude={"links", "corrections", "revision"}),
        )
        for box in result["boxes"]:
            box["visibility"] = visibility(
                box["bounds"][1],
                box["bounds"][3],
                req.scroll_origin,
                req.viewport_height,
            )
    edits = bool(req.links or req.corrections)
    if edits and req.revision != revision:
        raise HTTPException(409, "stale_revision")
    rows = result["boxes"]
    if edits:
        result["history"].append(
            {
                "revision": revision,
                "texts": [b["text"] for b in rows],
                "pairs": result.get("pairs", []),
            }
        )
        for i, text in req.corrections.items():
            if not 0 <= i < len(rows) or not text.strip() or len(text) > 1000:
                raise HTTPException(422, "invalid_box")
            rows[i].update(text=text, revision=revision + 1)
    if edits or not row:
        result["candidates"], result["pairs"] = link_boxes(rows, req.links)
    result["revision"] = revision + int(edits)
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            "SELECT 1 FROM material_extractions WHERE id=? AND sha256=?",
            (req.material_id, req.sha256),
        ).fetchone():
            raise HTTPException(409, "stale_material")
        if row:
            current = db.execute(
                "SELECT revision FROM ocr_cache WHERE key=?", (key,)
            ).fetchone()
            if not current or current[0] != revision:
                raise HTTPException(409, "stale_revision")
        if not row or edits:
            if (
                not row
                and db.execute("SELECT 1 FROM ocr_cache WHERE key=?", (key,)).fetchone()
            ):
                raise HTTPException(409, "retry_cached")
            db.execute(
                "INSERT OR REPLACE INTO ocr_cache VALUES (?,?,?,?)",
                (
                    key,
                    req.material_id,
                    result["revision"],
                    json.dumps(result, ensure_ascii=False, allow_nan=False),
                ),
            )
    return result


if __name__ == "__main__":
    worker_main()

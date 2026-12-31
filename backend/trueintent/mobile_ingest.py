"""Mobile capture ingest: long-screenshot slicing, keyframe deduplication, optional ffmpeg extraction & LAN QR sessions."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import shutil
import socket
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from PIL import Image, ImageOps, ImageDraw
from pydantic import BaseModel, Field, model_validator

from . import pdp_sequence, qr_svg, storage

_MAX_IMAGE_BYTES = 25 * 1024 * 1024
_MAX_VIDEO_BYTES = 80 * 1024 * 1024
_ALLOWED_MIME = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


def _inspect_mobile_image(
    data: bytes, max_bytes: int = _MAX_IMAGE_BYTES
) -> tuple[str, int, int]:
    if not data:
        raise ValueError("图片内容为空")
    if len(data) > max_bytes:
        raise ValueError(f"单张图片不能超过 {max_bytes // (1024 * 1024)} MiB")
    try:
        with Image.open(BytesIO(data)) as img:
            img.verify()
            fmt = img.format
            width, height = img.size
    except (OSError, SyntaxError) as exc:
        raise ValueError("图片无法解码，请重新选择完整的 PNG、JPEG 或 WebP 截图") from exc
    mime = _ALLOWED_MIME.get(fmt or "")
    if mime is None:
        raise ValueError("仅支持 PNG、JPEG、WebP 格式图片")
    if width < 32 or height < 32:
        raise ValueError("图片尺寸过小，请上传清晰手机截图")
    return mime, width, height


def _save_normalized_frame(
    img: Image.Image,
    filename: str,
    *,
    max_width: int = 1080,
    quality: int = 86,
    model_id: str = "mobile_ingest",
) -> dict[str, Any]:
    work = img.convert("RGB")
    if work.width > max_width:
        new_h = max(1, int(round(work.height * (max_width / float(work.width)))))
        work = work.resize((max_width, new_h), Image.Resampling.LANCZOS)

    buf = BytesIO()
    work.save(buf, format="JPEG", quality=quality, optimize=True)
    content = buf.getvalue()
    mat_id = str(uuid4())
    sha256 = hashlib.sha256(content).hexdigest()
    created_at = datetime.now(timezone.utc).isoformat()
    safe_name = Path(filename or "frame.jpg").stem[:80] + ".jpg"

    record = {
        "id": mat_id,
        "created_at": created_at,
        "sha256": sha256,
        "filename": safe_name,
        "mime": "image/jpeg",
        "width": work.width,
        "height": work.height,
        "model_id": model_id,
        "extracted": None,
    }
    storage.save_material(record, content)
    return {
        "material_id": mat_id,
        "filename": safe_name,
        "width": work.width,
        "height": work.height,
        "sha256": sha256,
        "raw_url": f"/api/materials/images/{mat_id}/raw",
    }


def slice_long_screenshot(
    data: bytes,
    filename: str = "long.png",
    *,
    target_aspect_ratio: float = 1.9,
    overlap_ratio: float = 0.12,
    max_slices: int = 10,
) -> dict[str, Any]:
    """Slice a tall scrolling mobile screenshot into ordered screen-sized MediaSlots/JourneySteps."""
    _inspect_mobile_image(data)
    aspect = max(1.2, min(2.6, float(target_aspect_ratio)))
    overlap = max(0.0, min(0.35, float(overlap_ratio)))
    cap = max(2, min(12, int(max_slices)))
    parent_sha = hashlib.sha256(data).hexdigest()

    with Image.open(BytesIO(data)) as src:
        src = ImageOps.exif_transpose(src)
        orig_w, orig_h = src.size
        slice_h = max(200, int(round(orig_w * aspect)))
        if orig_h <= int(slice_h * 1.15):
            offsets = [0]
            effective_h = orig_h
        else:
            effective_h = min(slice_h, orig_h)
            stride = max(100, int(round(effective_h * (1.0 - overlap))))
            offsets = list(range(0, max(1, orig_h - effective_h + 1), stride))
            last_start = max(0, orig_h - effective_h)
            if offsets[-1] < last_start:
                offsets.append(last_start)
            if len(offsets) > cap:
                # Evenly sample while strictly keeping start (0) and bottom (last_start)
                picked_idx = [
                    int(round(i * (len(offsets) - 1) / (cap - 1))) for i in range(cap)
                ]
                seen: list[int] = []
                for idx in picked_idx:
                    val = offsets[idx]
                    if not seen or val != seen[-1]:
                        seen.append(val)
                offsets = seen[:cap]

        slices_out: list[dict[str, Any]] = []
        total = len(offsets)
        for i, y0 in enumerate(offsets):
            y1 = (
                orig_h
                if total == 1 and effective_h == orig_h
                else min(orig_h, y0 + effective_h)
            )
            crop = src.crop((0, y0, orig_w, y1))
            saved = _save_normalized_frame(
                crop,
                f"{Path(filename).stem}_s{i + 1:02d}.jpg",
                model_id="mobile_long_slicer",
            )
            stage_guess, action_guess = "other", "阅读顺序"
            slices_out.append(
                {
                    "step_index": i + 1,
                    **saved,
                    "source_id": parent_sha,
                    "source_type": "long",
                    "timestamp_ms": None,
                    "step_id": saved["material_id"],
                    "frame_id": saved["material_id"],
                    "reviewed": False,
                    "overlap_px": max(0, offsets[i - 1] + effective_h - y0) if i else 0,
                    "y_start": int(y0),
                    "y_end": int(y1),
                    "is_above_fold": i == 0,
                    "stage_type_guess": stage_guess,
                    "user_action_guess": action_guess,
                }
            )

    return {
        "parent_sha256": parent_sha,
        "original_width": orig_w,
        "original_height": orig_h,
        "slice_count": len(slices_out),
        "slices": slices_out,
    }


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.clip(np.dot(a, b) / denom, -1.0, 1.0))


class Region(BaseModel):
    bbox_norm: tuple[float, float, float, float]
    role: str = "价格"
    text: str = ""

    @model_validator(mode="after")
    def bounds(self):
        x, y, w, h = self.bbox_norm
        if not (0 <= x < x + w <= 1 and 0 <= y < y + h <= 1):
            raise ValueError("框选范围越界")
        return self

    def box(self, width, height):
        x, y, w, h = self.bbox_norm
        return (
            int(x * width),
            int(y * height),
            int(np.ceil((x + w) * width)),
            int(np.ceil((y + h) * height)),
        )


class FocusCheck(BaseModel):
    material_ids: list[str] = Field(min_length=2, max_length=120)
    regions: list[Region] = Field(min_length=1)


def focus_changes(req):
    previous = None
    changes = []
    noise = [r for r in req.regions if r.role == "动画"]
    focus = [r for r in req.regions if r.role != "动画"]
    for mid in req.material_ids:
        raw = storage.get_material_raw(mid)
        if not raw:
            raise ValueError("原图不可用，请重新上传")
        with Image.open(BytesIO(raw[0])) as img:
            pixels = np.asarray(
                ImageOps.exif_transpose(img).convert("L").resize((540, 960)),
                dtype=np.int16,
            )
        if previous is not None:
            diff = np.abs(previous - pixels) > 32
            for r in focus:
                x, y, right, bottom = r.box(540, 960)
                if diff[y:bottom, x:right].sum() >= 3:
                    changes.append(mid)
                    break
            else:
                if noise:
                    for r in noise:
                        x, y, right, bottom = r.box(540, 960)
                        diff[y:bottom, x:right] = False
                    if diff.sum() >= 3:
                        changes.append(mid)
                    else:
                        continue
        previous = pixels
    return changes


class Mask(BaseModel):
    material_id: str
    regions: list[Region] = Field(min_length=1)


def redact(mask):
    raw = storage.get_material_raw(mask.material_id)
    if not raw:
        raise ValueError("原图不可用")
    with Image.open(BytesIO(raw[0])) as im:
        image = ImageOps.exif_transpose(im).convert("RGB")
        for region in mask.regions:
            ImageDraw.Draw(image).rectangle(region.box(*image.size), fill="black")
        result = _save_normalized_frame(
            image, "masked.jpg", quality=98, model_id="redacted", max_width=image.width
        )
        from .ocr_local import retire
        retire(mask.material_id, "remasked")
        return result


def dedup_keyframe_sequence(
    frames: list[tuple[bytes, str, float | None]],
    *,
    similarity_threshold: float = 0.92,
    max_steps: int = 10,
    regions: list[Region] | None = None,
) -> dict[str, Any]:
    """Deduplicate consecutive screen-recording / burst screenshots using perceptual visual cosine distance."""
    if not frames:
        raise ValueError("未收到有效截图帧")
    thresh = max(0.75, min(0.995, float(similarity_threshold)))
    cap = max(2, min(12, int(max_steps)))

    if len(frames) > 120:
        raise ValueError("请分段上传，每段最多 120 个候选")
    source = hashlib.sha256()
    for raw, _, _ in frames:
        source.update(hashlib.sha256(raw).digest())
    candidates, steps_out = [], []
    prev = None
    for idx, (raw, name, ts) in enumerate(frames):
        _inspect_mobile_image(raw)
        vec = pdp_sequence._perceptual_image_vector(raw)
        with Image.open(BytesIO(raw)) as im:
            img = ImageOps.exif_transpose(im).convert("RGB")
            pixels = np.asarray(img.convert("L").resize((540, 960)), dtype=np.int16)
            sharp = float(np.diff(pixels, axis=0).var())
            saved = _save_normalized_frame(img, name, model_id="mobile_keyframe_dedup")
        sim = _cosine_similarity(prev_vec, vec) if prev is not None else 0.0
        reason = "首帧"
        active = prev is None
        changed = []
        if prev is not None:
            diff = np.abs(pixels - prev) > 32
            for region in regions or []:
                x, y, r, b = region.box(540, 960)
                if diff[y:b, x:r].sum() >= 3:
                    changed.append(region.role)
            tiles = diff.reshape(24, 40, 12, 45).sum(axis=(1, 3))
            local = int(tiles[2:-1].max())
            if changed:
                active, reason = True, "关注区变化 · " + "、".join(changed)
            elif local >= 9 or sim < thresh and diff[80:920].sum() >= 20:
                active, reason = True, "局部变化，核对价格、规格与资格"
            else:
                reason = "相似画面或边栏变化"
        item = dict(
            **saved,
            source_id=source.hexdigest(),
            frame_id=saved["material_id"],
            step_id=saved["material_id"],
            source_type="video" if ts is not None else "image",
            timestamp_ms=round(ts * 1000) if ts is not None else None,
            elapsed_seconds=ts,  # Legacy source offset in seconds, never dwell time.
            stage_type_guess="other",
            user_action_guess="浏览当前页",
            transition_delta=round(max(0.0, 1.0 - sim), 5),
            selected=active,
            reason=reason,
            reviewed=False,
            sharpness=sharp,
            step_index=len(steps_out) + 1,
        )
        candidates.append(item)
        if (
            not active
            and sharp > steps_out[-1]["sharpness"] * 1.15
            and idx > 1
            and not changed
        ):
            steps_out.pop()["selected"] = False
            item.update(
                selected=True,
                reason="相似画面中较清晰的一帧",
                step_index=len(steps_out) + 1,
            )
        if item["selected"]:
            steps_out.append(item)
            prev, prev_vec = pixels, vec
    # Keep blurred transitions recoverable, and retain any explicit focus changes.
    for a, m, z in zip(steps_out, steps_out[1:], steps_out[2:]):
        if (
            m["timestamp_ms"] is not None
            and m["reason"].startswith("局部变化")
            and m["sharpness"] < 0.15 * min(a["sharpness"], z["sharpness"])
        ):
            m.update(selected=False, reason="疑似模糊转场，可恢复核对")
    steps_out = [s for s in steps_out if s["selected"]]
    for number, item in enumerate(steps_out, 1):
        item["step_index"] = number
    n = len(steps_out)
    return dict(
        total_input_frames=len(frames),
        kept_count=n,
        dropped_duplicate_count=len(frames) - n,
        similarity_threshold=thresh,
        steps=steps_out,
        candidates=candidates,
        guidance="请补帧或转单页体检"
        if n < 2
        else "请人工选取或分段"
        if n > cap
        else "请复核后送模",
    )


def extract_frames_from_video_bytes(
    video_bytes: bytes,
    filename: str = "recording.mp4",
    *,
    sample_fps: float = 1.0,
    similarity_threshold: float = 0.92,
    max_steps: int = 10,
    max_raw_frames: int = 90,
) -> dict[str, Any]:
    """Fallback server-side video extraction via system ffmpeg when client browser canvas extraction is skipped."""
    if not video_bytes:
        raise ValueError("录屏文件为空")
    if len(video_bytes) > _MAX_VIDEO_BYTES:
        raise ValueError(
            "录屏文件超过 80 MiB，请裁剪到 60 秒以内或在手机上传页直接抽帧上传"
        )

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError(
            "服务器未安装 ffmpeg；请改用手机/浏览器上传页本地自动抽帧，或直接上传滚动长截图/多张截图"
        )

    fps = max(0.25, min(4.0, float(sample_fps)))
    raw_cap = max(2, min(120, int(max_raw_frames)))
    ext = Path(filename or "recording.mp4").suffix.lower()
    if ext not in {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}:
        ext = ".mp4"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        in_path = tmp / f"input{ext}"
        in_path.write_bytes(video_bytes)
        out_pattern = str(tmp / "frame_%04d.jpg")
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(in_path),
            "-vf",
            f"fps={fps},scale='min(1080,iw)':-2",
            "-frames:v",
            str(raw_cap),
            "-q:v",
            "3",
            out_pattern,
        ]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=60, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(
                "录屏抽帧超时（超过 60 秒），请缩短视频时长或改用浏览端抽帧"
            ) from exc
        if proc.returncode != 0:
            err = (proc.stderr or "").strip()[:240]
            raise ValueError(f"ffmpeg 拆帧失败：{err or '请检查视频格式是否完整'}")

        frame_paths = sorted(tmp.glob("frame_*.jpg"))
        if not frame_paths:
            raise ValueError("未能从录屏中提取出有效画面帧")
        frames = [
            (p.read_bytes(), p.name, round(idx / fps, 2))
            for idx, p in enumerate(frame_paths)
        ]

    res = dedup_keyframe_sequence(
        frames, similarity_threshold=similarity_threshold, max_steps=max_steps
    )
    res["source_mode"] = "server_ffmpeg"
    return res


def detect_lan_ipv4() -> str:
    """Return local LAN IPv4 address via non-sending UDP socket route lookup, or 127.0.0.1."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.2)
        sock.connect(("8.8.8.8", 80))
        ip = str(sock.getsockname()[0] or "")
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    try:
        host_ip = socket.gethostbyname(socket.gethostname())
        if host_ip and not host_ip.startswith("127."):
            return host_ip
    except OSError:
        pass
    return "127.0.0.1"


def _token_sha256(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public_session_view(session: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in session.items() if k not in ("token_hash","owner_hash","local_url","mobile_url")}


def create_capture_session(
    *,
    app_platform: str = "other",
    journey_name: str = "移动端购买链路",
    request_host: str = "127.0.0.1:8000",
    request_scheme: str = "http",
    ttl_minutes: int = 30,
    session_version: int = 1,
) -> dict[str, Any]:
    """Create a short-lived LAN mobile capture upload session + inline QR SVG."""
    session_id = secrets.token_urlsafe(7).replace("-", "").replace("_", "")[:10]
    token = secrets.token_urlsafe(12)
    now = datetime.now(timezone.utc)
    expires_at = (
        now + timedelta(minutes=max(5, min(240, int(ttl_minutes))))
    ).isoformat()

    lan_ip = detect_lan_ipv4()
    clean_host = (request_host or "127.0.0.1:8000").strip()
    if ":" in clean_host and not clean_host.startswith("["):
        hostname, port_suffix = clean_host.split(":", 1)
        port_part = f":{port_suffix}"
    else:
        hostname, port_part = clean_host, ""

    scheme = "https" if request_scheme == "https" else "http"
    mobile_host = (
        f"{lan_ip}{port_part}"
        if hostname in {"127.0.0.1", "localhost", "0.0.0.0"} and lan_ip != "127.0.0.1"
        else clean_host
    )
    query = f"s={session_id}&t={token}"
    separator = "#" if session_version == 2 else "?"
    mobile_url = f"{scheme}://{mobile_host}/mobile-capture{separator}{query}"
    local_url = f"{scheme}://{clean_host}/mobile-capture{separator}{query}"
    svg = qr_svg.generate_qr_svg(mobile_url, scale=6)

    record = {
        "owner_hash": _token_sha256(owner := secrets.token_urlsafe(24)),
        "id": session_id,
        "created_at": now.isoformat(),
        "expires_at": expires_at,
        "token_hash": _token_sha256(token),
        "app_platform": app_platform,
        "journey_name": journey_name,
        "lan_ip": lan_ip,
        "session_version": session_version,
        "items": [],
    }
    storage.save_mobile_capture_session(record)
    return {
        "session_id": session_id,
        "owner_token": owner,
        "token": token,
        "expires_at": expires_at,
        "app_platform": app_platform,
        "journey_name": journey_name,
        "lan_ip": lan_ip,
        "mobile_url": mobile_url,
        "local_url": local_url,
        "qr_svg": svg,
        "items": [],
    }


def verify_capture_session(session_id: str, token: str) -> dict[str, Any]:
    """Validate existence, expiry, and constant-time SHA-256 token match for a capture session."""
    session = storage.get_mobile_capture_session(session_id)
    if session is None:
        raise LookupError(f"扫码上传会话不存在：{session_id}")
    if token and hmac.compare_digest(_token_sha256(token), session.get("owner_hash", "")):
        return _public_session_view(session)
    if not token or not hmac.compare_digest(
        _token_sha256(token), str(session.get("token_hash", ""))
    ):
        raise PermissionError("上传访问口令无效，请重新扫码")
    expires_raw = str(session.get("expires_at") or "")
    try:
        expires_dt = datetime.fromisoformat(expires_raw)
        if datetime.now(timezone.utc) > expires_dt:
            raise PermissionError("扫码上传会话已过期，请在电脑端重新生成二维码")
    except (TypeError, ValueError) as exc:
        raise PermissionError("无有效会话期限") from exc
    return _public_session_view(session)


def append_capture_items(
    session_id: str,
    token: str,
    new_steps: list[dict[str, Any]],
    *,
    replace: bool = False,
) -> dict[str, Any]:
    """Append or replace captured mobile steps on an authenticated session and re-index 1..12."""
    verify_capture_session(session_id, token)
    raw_session = storage.get_mobile_capture_session(session_id)
    if not raw_session or not hmac.compare_digest(_token_sha256(token), raw_session["token_hash"]):
        raise PermissionError("上传访问口令无效")
    assert raw_session is not None
    existing = [] if replace else list(raw_session.get("items") or [])
    combined = existing + list(new_steps)
    if len(combined) > 120:
        raise ValueError("候选超过 120，请分段上传")
    reindexed: list[dict[str, Any]] = []
    for idx, step in enumerate(combined, start=1):
        entry = dict(step)
        entry["step_index"] = idx
        reindexed.append(entry)
    raw_session["items"] = reindexed
    raw_session["updated_at"] = datetime.now(timezone.utc).isoformat()
    if raw_session.get("session_version")==2:
        raw_session["token_hash"]=""
        with storage.connect() as db:
            updated=db.execute("UPDATE mobile_capture_sessions SET payload=? WHERE id=? AND json_extract(payload, '$.token_hash')=?",
                (json.dumps(raw_session, ensure_ascii=False),session_id,_token_sha256(token)))
            if updated.rowcount!=1: raise PermissionError("上传会话已使用")
    else:
        storage.save_mobile_capture_session(raw_session)
    return _public_session_view(raw_session)

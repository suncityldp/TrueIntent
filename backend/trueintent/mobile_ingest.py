"""Mobile capture ingest: long-screenshot slicing, keyframe deduplication, optional ffmpeg extraction & LAN QR sessions."""

from __future__ import annotations

import hashlib
import hmac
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
from PIL import Image

from . import pdp_sequence, qr_svg, storage

_MAX_IMAGE_BYTES = 25 * 1024 * 1024
_MAX_VIDEO_BYTES = 80 * 1024 * 1024
_ALLOWED_MIME = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


def _inspect_mobile_image(data: bytes, max_bytes: int = _MAX_IMAGE_BYTES) -> tuple[str, int, int]:
    if not data:
        raise ValueError("图片内容为空")
    if len(data) > max_bytes:
        raise ValueError(f"单张图片不能超过 {max_bytes // (1024 * 1024)} MiB")
    with Image.open(BytesIO(data)) as img:
        img.verify()
        fmt = img.format
        width, height = img.size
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
        src.load()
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
                picked_idx = [int(round(i * (len(offsets) - 1) / (cap - 1))) for i in range(cap)]
                seen: list[int] = []
                for idx in picked_idx:
                    val = offsets[idx]
                    if not seen or val != seen[-1]:
                        seen.append(val)
                offsets = seen[:cap]

        slices_out: list[dict[str, Any]] = []
        total = len(offsets)
        for i, y0 in enumerate(offsets):
            y1 = orig_h if total == 1 and effective_h == orig_h else min(orig_h, y0 + effective_h)
            crop = src.crop((0, y0, orig_w, y1))
            saved = _save_normalized_frame(
                crop,
                f"{Path(filename).stem}_s{i + 1:02d}.jpg",
                model_id="mobile_long_slicer",
            )
            if i == 0:
                stage_guess = "pdp_above_fold"
                action_guess = "打开商品详情首屏"
            elif i == total - 1:
                stage_guess = "pdp_scroll"
                action_guess = "滑到底部查看参数与售后保障"
            else:
                stage_guess = "pdp_scroll"
                action_guess = f"继续下滑浏览第 {i + 1} 屏"

            slices_out.append({
                "step_index": i + 1,
                **saved,
                "y_start": int(y0),
                "y_end": int(y1),
                "is_above_fold": i == 0,
                "stage_type_guess": stage_guess,
                "user_action_guess": action_guess,
            })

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


def dedup_keyframe_sequence(
    frames: list[tuple[bytes, str, float | None]],
    *,
    similarity_threshold: float = 0.92,
    max_steps: int = 10,
) -> dict[str, Any]:
    """Deduplicate consecutive screen-recording / burst screenshots using perceptual visual cosine distance."""
    if not frames:
        raise ValueError("未收到有效截图帧")
    thresh = max(0.75, min(0.995, float(similarity_threshold)))
    cap = max(2, min(12, int(max_steps)))

    validated: list[tuple[bytes, str, float | None, np.ndarray]] = []
    for raw_bytes, fname, ts in frames:
        _inspect_mobile_image(raw_bytes)
        vec = pdp_sequence._perceptual_image_vector(raw_bytes)
        validated.append((raw_bytes, fname, ts, vec))

    # Candidate selection against last kept frame
    kept: list[tuple[int, bytes, str, float | None, np.ndarray, float]] = []
    for idx, (raw_bytes, fname, ts, vec) in enumerate(validated):
        if idx == 0:
            kept.append((idx, raw_bytes, fname, ts, vec, 1.0))
            continue
        prev_vec = kept[-1][4]
        sim = _cosine_similarity(prev_vec, vec)
        is_last = idx == len(validated) - 1
        if sim < thresh or (is_last and sim < 0.96):
            kept.append((idx, raw_bytes, fname, ts, vec, max(0.0, 1.0 - sim)))

    if len(kept) > cap:
        # Always preserve first and final transition, keep largest transition deltas in between
        interior = kept[1:-1]
        interior_sorted = sorted(interior, key=lambda item: item[5], reverse=True)[: cap - 2]
        interior_chrono = sorted(interior_sorted, key=lambda item: item[0])
        kept = [kept[0], *interior_chrono, kept[-1]]

    steps_out: list[dict[str, Any]] = []
    total_kept = len(kept)
    for pos, (_, raw_bytes, fname, ts, _, delta) in enumerate(kept):
        with Image.open(BytesIO(raw_bytes)) as img:
            img.load()
            saved = _save_normalized_frame(img, fname, model_id="mobile_keyframe_dedup")
        if pos == 0:
            stage_guess = "pdp_above_fold"
            action_guess = "进入页面首屏"
        elif pos == total_kept - 1 and total_kept >= 3:
            stage_guess = "checkout_confirm"
            action_guess = "到达关键决策/结算页"
        else:
            stage_guess = "other"
            action_guess = f"点击切换至第 {pos + 1} 步"
        steps_out.append({
            "step_index": pos + 1,
            **saved,
            "elapsed_seconds": round(float(ts), 2) if ts is not None else None,
            "transition_delta": round(float(delta), 4),
            "stage_type_guess": stage_guess,
            "user_action_guess": action_guess,
        })

    return {
        "total_input_frames": len(validated),
        "kept_count": len(steps_out),
        "dropped_duplicate_count": len(validated) - len(steps_out),
        "similarity_threshold": thresh,
        "steps": steps_out,
    }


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
        raise ValueError("录屏文件超过 80 MiB，请裁剪到 60 秒以内或在手机上传页直接抽帧上传")

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError("服务器未安装 ffmpeg；请改用手机/浏览器上传页本地自动抽帧，或直接上传滚动长截图/多张截图")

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
            f"fps={fps},scale='min(720,iw)':-2",
            "-frames:v",
            str(raw_cap),
            "-q:v",
            "3",
            out_pattern,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("录屏抽帧超时（超过 60 秒），请缩短视频时长或改用浏览端抽帧") from exc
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

    res = dedup_keyframe_sequence(frames, similarity_threshold=similarity_threshold, max_steps=max_steps)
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
    return {k: v for k, v in session.items() if k != "token_hash"}


def create_capture_session(
    *,
    app_platform: str = "other",
    journey_name: str = "移动端购买链路",
    request_host: str = "127.0.0.1:8000",
    request_scheme: str = "http",
    ttl_minutes: int = 30,
) -> dict[str, Any]:
    """Create a short-lived LAN mobile capture upload session + inline QR SVG."""
    session_id = secrets.token_urlsafe(7).replace("-", "").replace("_", "")[:10]
    token = secrets.token_urlsafe(12)
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(minutes=max(5, min(240, int(ttl_minutes))))).isoformat()

    lan_ip = detect_lan_ipv4()
    clean_host = (request_host or "127.0.0.1:8000").strip()
    if ":" in clean_host and not clean_host.startswith("["):
        hostname, port_suffix = clean_host.split(":", 1)
        port_part = f":{port_suffix}"
    else:
        hostname, port_part = clean_host, ""

    scheme = "https" if request_scheme == "https" else "http"
    mobile_host = f"{lan_ip}{port_part}" if hostname in {"127.0.0.1", "localhost", "0.0.0.0"} and lan_ip != "127.0.0.1" else clean_host
    query = f"s={session_id}&t={token}"
    mobile_url = f"{scheme}://{mobile_host}/mobile-capture?{query}"
    local_url = f"{scheme}://{clean_host}/mobile-capture?{query}"
    svg = qr_svg.generate_qr_svg(mobile_url, scale=6)

    record = {
        "id": session_id,
        "created_at": now.isoformat(),
        "expires_at": expires_at,
        "token_hash": _token_sha256(token),
        "app_platform": app_platform,
        "journey_name": journey_name,
        "lan_ip": lan_ip,
        "mobile_url": mobile_url,
        "local_url": local_url,
        "items": [],
    }
    storage.save_mobile_capture_session(record)
    return {
        "session_id": session_id,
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
    if not token or not hmac.compare_digest(_token_sha256(token), str(session.get("token_hash", ""))):
        raise PermissionError("上传访问口令无效，请重新扫码")
    expires_raw = str(session.get("expires_at") or "")
    try:
        expires_dt = datetime.fromisoformat(expires_raw)
        if datetime.now(timezone.utc) > expires_dt:
            raise PermissionError("扫码上传会话已过期，请在电脑端重新生成二维码")
    except ValueError:
        pass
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
    assert raw_session is not None
    existing = [] if replace else list(raw_session.get("items") or [])
    combined = (existing + list(new_steps))[:12]
    reindexed: list[dict[str, Any]] = []
    for idx, step in enumerate(combined, start=1):
        entry = dict(step)
        entry["step_index"] = idx
        reindexed.append(entry)
    raw_session["items"] = reindexed
    raw_session["updated_at"] = datetime.now(timezone.utc).isoformat()
    storage.save_mobile_capture_session(raw_session)
    return _public_session_view(raw_session)

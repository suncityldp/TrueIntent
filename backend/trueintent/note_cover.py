"""Local, read-only cover inspection. Preview thresholds are layout heuristics only."""

from __future__ import annotations

import hashlib
import math
from io import BytesIO
from statistics import median
from struct import error as StructError

from PIL import Image, ImageOps

from . import ocr_local

MAX_BYTES = 10 * 1024 * 1024
THUMBNAIL_WIDTH = 180
MIN_CONFIDENCE = 0.75
_FORMATS = ("JPEG", "PNG", "WEBP")


def _image(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("封面不能为空，文件最大 10 MiB")
    try:
        with Image.open(BytesIO(raw), formats=_FORMATS) as src:
            if (
                not (32 <= min(src.size) and max(src.size) <= 4096)
                or getattr(src, "n_frames", 1) != 1
            ):
                raise ValueError("请用单帧封面，宽和高分别在 32 至 4096 像素之间")
            src.verify()
        with Image.open(BytesIO(raw), formats=_FORMATS) as src:
            image = ImageOps.exif_transpose(src)
            # OCR must not recover text hidden in the RGB channels of transparent pixels.
            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                opaque = Image.new("RGB", rgba.size, "white")
                opaque.paste(rgba, mask=rgba.getchannel("A"))
                return opaque, rgba.getchannel("A").getextrema()[0] < 255
            return image.convert("RGB"), False
    except (
        OSError,
        SyntaxError,
        EOFError,
        StructError,
        OverflowError,
        Image.DecompressionBombError,
    ):
        raise ValueError("请上传可正常打开的单帧 PNG、JPEG 或 WebP 封面") from None


def _read_text(image, raw, transparent):
    state = ocr_local.status()
    if not state["available"]:
        return "unavailable", state["reason"], []
    try:
        if transparent:
            flattened = BytesIO()
            image.save(flattened, format="PNG")
            raw = flattened.getvalue()
        result = ocr_local.predict(raw, 0, None)
        if result.get("reason"):
            reason = result["reason"]
            if reason not in ("timeout", "inference_failed", "invalid_image"):
                reason = "inference_failed"
            return "failed", reason, []
        if (result["width"], result["height"]) != image.size:
            return "failed", "dimension_mismatch", []
        lines = []
        for box in result["boxes"]:
            confidence = box["confidence"]
            if not 0 <= confidence <= 1:
                raise ValueError("confidence")
            text = box["text"].strip()
            if confidence < MIN_CONFIDENCE or not text:
                continue
            x, y, r, b = box["bounds"]
            h, ratio = box["height_px"], box["contrast"]
            if not (
                0 <= x < r <= image.width
                and 0 <= y < b <= image.height
                and 0 < h <= math.hypot(*image.size)
            ):
                raise ValueError("geometry")
            if ratio is not None and not 1 <= ratio <= 21:
                raise ValueError("contrast")
            lines.append(
                {
                    "text": text,
                    "bounds": [x, y, r, b],
                    "confidence": round(confidence, 3),
                    "thumbnail_height_px": round(h * THUMBNAIL_WIDTH / image.width, 1),
                    "contrast": round(ratio, 2) if ratio is not None else None,
                }
            )
    except (OSError, TimeoutError):
        return "failed", "inference_failed", []
    except (KeyError, ValueError, TypeError, AttributeError):
        return "failed", "invalid_ocr_result", []
    if not result["boxes"]:
        return "empty", "no_text_detected", []
    if not lines:
        return "uncertain", "low_confidence", []
    lines.sort(key=lambda row: (row["bounds"][1], row["bounds"][0]))
    return "ok", None, lines


def _findings(image, transparent, lines):
    width, height = image.size
    findings = []

    def flag(code, evidence, advice, severity="tip"):
        findings.append(
            {"code": code, "severity": severity, "evidence": evidence, "advice": advice}
        )

    if width < THUMBNAIL_WIDTH:
        flag(
            "low_resolution",
            f"原图宽 {width} 像素，按 {THUMBNAIL_WIDTH} 像素宽预览时要放大。",
            "用原始设计稿重新导出更大尺寸，检查细笔画是否仍清楚。",
            "risk",
        )
    if transparent:
        flag(
            "transparent",
            "封面有透明像素，本次按白色底图测量。",
            "导出前铺好预期底色，再核对文字和边缘。",
        )
    dx, dy = max(0, width - height) / 2, max(0, height - width) / 2
    axis, margin = ("左右", dx) if dx else ("上下", dy)
    if not lines:
        if all(lo == hi for lo, hi in image.getextrema()):
            flag(
                "blank",
                "合成到白底后，整张图片只有一种颜色。",
                "检查导出图层，确认主图或标题实际可见。",
                "risk",
            )
        elif margin >= 0.1 * max(width, height):
            flag(
                "square_preview",
                f"若居中裁成正方形，{axis}各会裁去约 {math.ceil(margin)} 像素。",
                "将图片居中缩成方形预览，手工确认关键文字和主体没有落在裁切区。",
            )
        return findings

    small = [row for row in lines if row["thumbnail_height_px"] < 9]
    if small:
        least = min(small, key=lambda x: x["thumbnail_height_px"])
        flag(
            "small_text",
            f"{len(small)} 处文字框缩至不足 9 像素高，「{least['text'][:20]}」约 {least['thumbnail_height_px']:g} 像素。",
            f"将关键信息在原图上的文字框增高至约 {math.ceil(10 * width / THUMBNAIL_WIDTH)} 像素以上。删减修饰语，保留价格或效果的必要条件。",
            "risk",
        )

    faint = [
        row for row in lines if row["contrast"] is not None and row["contrast"] < 3
    ]
    if faint:
        item = min(faint, key=lambda x: x["contrast"])
        flag(
            "low_contrast",
            f"有 {len(faint)} 处文字与平坦背景的估计对比度低于 3 比 1。「{item['text'][:20]}」约为 {item['contrast']:g} 比 1。",
            "给这行字加纯色底，拉开字色与底色的明暗差，再缩小检查。",
            "risk",
        )

    cropped = [
        line
        for line in lines
        if not (
            dx <= line["bounds"][0]
            and line["bounds"][2] <= width - dx
            and dy <= line["bounds"][1]
            and line["bounds"][3] <= height - dy
        )
    ]
    if cropped:
        flag(
            "square_crop",
            f"若居中裁成正方形，{len(cropped)} 处文字框会被裁切，包括「{cropped[0]['text'][:20]}」。",
            f"需要兼顾方形预览时，把关键字放进中央方框，{axis}各留至少 {math.ceil(margin)} 像素。",
        )

    heights = [row["thumbnail_height_px"] for row in lines]
    if len(lines) >= 4 and max(heights) <= 1.25 * median(heights):
        flag(
            "flat_hierarchy",
            f"检测到 {len(lines)} 处文字，最大框高约 {max(heights):g} 像素，中位数约 {median(heights):g} 像素，主次接近。",
            "只放大一个核心结论，和必要条件放在一起，把其他说明移到第二张图。",
        )
    return findings


def inspect_cover(raw: bytes, *, use_ocr: bool = True) -> dict:
    """Use the reviewed cover in memory, without persisting it or sending it to a provider."""
    image, transparent = _image(raw)
    width, height = image.size
    if use_ocr:
        status, reason, lines = _read_text(image, raw, transparent)
    else:
        status, reason, lines = "disabled", None, []
    return {
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "thumbnail_width": THUMBNAIL_WIDTH,
        "ocr_status": status,
        "ocr_reason": reason,
        "ocr_text": "\n".join(row["text"] for row in lines),
        "lines": lines,
        "findings": _findings(image, transparent, lines),
    }

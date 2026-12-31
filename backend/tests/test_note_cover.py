"""Exercise both image decoding and a controlled local OCR pipeline."""

import hashlib
import json
import os
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from trueintent import note_cover as cover
from trueintent import ocr_local


def picture(size=(1080, 1440), *, color="white", fmt="PNG", mode="RGB", **kwargs):
    out = BytesIO()
    Image.new(mode, size, color).save(out, format=fmt, **kwargs)
    return out.getvalue()


def codes(report):
    return {x["code"] for x in report["findings"]}


def line(text, y, height, *, confidence=0.95, contrast=None):
    return {
        "text": text,
        "bounds": [50, y, 560, y + height],
        "confidence": confidence,
        "height_px": height,
        "contrast": contrast,
    }


def fake_ocr(monkeypatch, boxes):
    monkeypatch.setattr(ocr_local, "status", lambda: {"available": True})
    monkeypatch.setattr(
        ocr_local,
        "predict",
        lambda *args: {"boxes": boxes, "width": 1080, "height": 1440},
    )


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"secret-bytes",
        picture(fmt="GIF"),
        picture()[:96],
        picture((4097, 80)),
        picture((31, 80)),
        b"s" * (cover.MAX_BYTES + 1),
    ],
)
def test_untrusted_image_rejected_without_ocr(bad, monkeypatch):
    monkeypatch.setattr(
        ocr_local, "status", lambda: pytest.fail("OCR reached before verification")
    )
    with pytest.raises(ValueError) as exc:
        cover.inspect_cover(bad)
    assert "secret" not in str(exc.value)


def test_rejects_animated_png():
    frame = Image.new("RGB", (300, 400), "black")
    raw = picture((300, 400), save_all=True, append_images=[frame])
    with pytest.raises(ValueError):
        cover.inspect_cover(raw, use_ocr=False)


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_manual_mode_reads_dimensions_and_digest_but_does_not_run_ocr(fmt, monkeypatch):
    monkeypatch.setattr(ocr_local, "status", lambda: pytest.fail("explicitly disabled"))
    raw = picture((160, 240), fmt=fmt)
    out = cover.inspect_cover(raw, use_ocr=False)
    assert out["ocr_status"] == "disabled" and not out["ocr_text"]
    assert (out["width"], out["height"]) == (160, 240)
    assert out["sha256"] == hashlib.sha256(raw).hexdigest()
    assert "low_resolution" in codes(out)
    assert "small_text" not in codes(out)
    json.dumps(out, allow_nan=False)


def test_exif_orientation_matches_reader():
    exif = Image.Exif()
    exif[274] = 6
    out = cover.inspect_cover(picture((400, 300), fmt="JPEG", exif=exif), use_ocr=False)
    assert (out["width"], out["height"]) == (300, 400)


def test_measures_text_at_preview_width_and_stress_tests_square_crop(monkeypatch):
    fake_ocr(
        monkeypatch,
        [
            line("小字说明", 960, 42, contrast=2.3),
            line("一句话重点", 140, 120, contrast=8.1),
            line("错读的低价", 500, 120, confidence=0.55),
        ],
    )
    out = cover.inspect_cover(picture())
    assert out["ocr_status"] == "ok" and out["ocr_text"] == "一句话重点\n小字说明"
    assert out["lines"][1]["thumbnail_height_px"] == 7
    assert out["lines"][0]["bounds"] == [50, 140, 560, 260]
    assert out["thumbnail_width"] == 180
    assert {"square_crop", "small_text", "low_contrast"} <= codes(out)
    assert "错读的低价" not in json.dumps(out, ensure_ascii=False)
    for x in out["findings"]:
        assert x["severity"] in {"risk", "tip"} and x["evidence"] and x["advice"]


def test_multiple_equal_size_rows_report_weak_focus_not_unknown_contrast(monkeypatch):
    fake_ocr(monkeypatch, [line(f"提示{i}", 200 + i * 160, 90) for i in range(5)])
    out = cover.inspect_cover(picture())
    assert "flat_hierarchy" in codes(out)
    assert not codes(out) & {"square_crop", "low_contrast", "small_text"}


def test_sparse_legible_cover_avoids_false_alarms(monkeypatch):
    fake_ocr(
        monkeypatch,
        [line("家用空调怎么选", 400, 120, contrast=10.9), line("对比表", 700, 64)],
    )
    out = cover.inspect_cover(picture())
    assert not codes(out) & {
        "square_crop",
        "low_contrast",
        "small_text",
        "flat_hierarchy",
    }
    assert out["lines"][1]["contrast"] is None


@pytest.mark.parametrize(
    ("rows", "expected"),
    [([], "empty"), ([line("误识别", 200, 90, confidence=0.4)], "uncertain")],
)
def test_unknown_is_not_verified(rows, expected, monkeypatch):
    fake_ocr(monkeypatch, rows)
    out = cover.inspect_cover(picture())
    assert out["ocr_status"] == expected
    assert not out["ocr_text"] and not out["lines"] and out["ocr_reason"]


def test_ocr_unavailable_does_not_trigger_model(monkeypatch):
    monkeypatch.setattr(
        ocr_local, "status", lambda: {"available": False, "reason": "invalid_model"}
    )
    monkeypatch.setattr(
        ocr_local, "predict", lambda *a: pytest.fail("unverified OCR model")
    )
    out = cover.inspect_cover(picture())
    assert out["ocr_status"] == "unavailable" and out["ocr_reason"] == "invalid_model"


@pytest.mark.parametrize(
    "mode", ["timeout", "process_error", "wrong_dimensions", "bad_number"]
)
def test_engine_failure_does_not_reveal_paths_or_report_text(mode, monkeypatch):
    def fail(*args):
        if mode == "timeout":
            return {"reason": "timeout"}
        if mode == "process_error":
            raise OSError("private-path")
        if mode == "wrong_dimensions":
            return {"width": 400, "height": 600, "boxes": [line("别的图片", 60, 40)]}
        return {
            "width": 1080,
            "height": 1440,
            "boxes": [line("异常", 40, 120, contrast=float("nan"))],
        }

    monkeypatch.setattr(ocr_local, "status", lambda: {"available": True})
    monkeypatch.setattr(ocr_local, "predict", fail)
    out = cover.inspect_cover(picture())
    assert out["ocr_status"] == "failed" and not out["ocr_text"]
    assert out["ocr_reason"] and "private-path" not in json.dumps(out, allow_nan=False)


def test_transparent_pixels_are_composited_before_ocr(monkeypatch):
    raw = picture((200, 240), mode="RGBA", color=(0, 0, 0, 0))

    def check(data, *args):
        with Image.open(BytesIO(data)) as image:
            assert image.getpixel((20, 20)) == (255, 255, 255)
        return {"boxes": [], "width": 200, "height": 240}

    monkeypatch.setattr(ocr_local, "status", lambda: {"available": True})
    monkeypatch.setattr(ocr_local, "predict", check)
    result = cover.inspect_cover(raw)
    assert "transparent" in codes(result)
    assert result["sha256"] == hashlib.sha256(raw).hexdigest()


def test_missing_ocr_can_still_surface_blank_or_strongly_cropped_images():
    blank = cover.inspect_cover(picture((240, 240)), use_ocr=False)
    assert "blank" in codes(blank)
    raw = BytesIO()
    im = Image.new("RGB", (900, 1200), "white")
    im.paste("black", (100, 10, 720, 80))
    im.save(raw, format="PNG")
    data = cover.inspect_cover(raw.getvalue(), use_ocr=False)
    assert "square_preview" in codes(data)
    assert "square_crop" not in codes(data)
    assert "blank" not in codes(data)


def test_does_not_echo_worker_failure_or_unverified_text(monkeypatch):
    monkeypatch.setattr(ocr_local, "status", lambda: {"available": True})
    monkeypatch.setattr(ocr_local, "predict", lambda *a: {"reason": "private-input"})
    out = cover.inspect_cover(picture())
    assert out["ocr_status"] == "failed" and "private-input" not in json.dumps(out)


def test_real_local_ocr_cover_pair():
    """Controlled raster pair. No customer assets, downloaded fonts or model calls."""
    font = Path(os.environ.get("WINDIR", ".")) / "Fonts" / "msyhbd.ttc"
    if not font.exists() or not ocr_local.status()["available"]:
        pytest.skip(
            "Requires the local Chinese test font and optional verified OCR package"
        )

    def inspect(fixed):
        image = Image.new("RGB", (900, 1200), "white")
        draw = ImageDraw.Draw(image)
        for y, text, size, color in [
            (300 if fixed else 20, "家用空调怎么选", 95, "#152843"),
            (520, "实测 3 款", 72, "#17304b"),
            (780, "仅限会员", 56 if fixed else 35, "#163155" if fixed else "#b0b0b0"),
        ]:
            draw.text(
                (60, y), text, font=ImageFont.truetype(str(font), size), fill=color
            )
        raw = BytesIO()
        image.save(raw, format="PNG")
        return cover.inspect_cover(raw.getvalue())

    before, after = inspect(False), inspect(True)
    for report in (before, after):
        assert report["ocr_status"] == "ok"
        assert (
            "家用空调怎么选" in report["ocr_text"] and "仅限会员" in report["ocr_text"]
        )
    assert {"small_text", "low_contrast", "square_crop"} <= codes(before)
    assert not codes(after)
    assert (
        before["lines"][-1]["thumbnail_height_px"]
        < after["lines"][-1]["thumbnail_height_px"]
    )

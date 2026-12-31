"""Explicit boundaries for an offline text review, transient image inspection and AI reading."""

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from . import note_cover, xhs, xhs_outcomes, xhs_panel, xhs_reader

router = APIRouter()
router.include_router(xhs_reader.router)
router.include_router(xhs_outcomes.router)
router.include_router(xhs_panel.router)
NO_STORE = {"Cache-Control": "no-store"}


@router.post("/creator/xhs")
def inspect_note(data: xhs.Note | xhs.GoalNote):
    return JSONResponse(xhs.analyze(data), headers=NO_STORE)


@router.post("/creator/xhs/cover")
def cover(
    file: UploadFile,
    redacted: Annotated[bool, Form()] = False,
    use_ocr: Annotated[bool, Form()] = True,
):
    if not redacted:
        raise HTTPException(422, "请确认已移除个人信息")
    raw = file.file.read(note_cover.MAX_BYTES + 1)
    if len(raw) > note_cover.MAX_BYTES:
        raise HTTPException(413, "封面文件最大 10 MiB")
    try:
        result = note_cover.inspect_cover(raw, use_ocr=use_ocr)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return JSONResponse(result, headers=NO_STORE)

"""Typed image-note operations for MCP and the local skill. Same handlers as HTTP."""

import base64
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from fastapi import HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from . import (
    note_cover,
    xhs,
)
from . import xhs_outcomes as ledger
from . import xhs_panel as panel
from . import xhs_reader as reader
from .xhs_goals import ENTRIES, GOALS


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: Literal["xiaohongshu"]


class Catalog(Scope):
    action: Literal["catalog"]


class Inspect(Scope):
    action: Literal["inspect_image"]
    file_path: Path
    redacted: StrictBool


class Compare(Scope):
    action: Literal["compare_edits"]
    a: xhs.GoalNote
    b: xhs.GoalNote


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft: Literal["A", "B"] = "A"
    page: int = Field(strict=True, ge=1, le=13, description="1=封面，2 起为内页")
    file_path: Path
    redacted: StrictBool


class WithPictures(Scope):
    images: list[Attachment] = Field(default_factory=list, max_length=26)


class Quick(WithPictures):
    action: Literal["reader"]
    data: reader.ReaderRequest


class Estimate(WithPictures):
    action: Literal["panel_estimate"]
    data: panel.Panel


class Execute(WithPictures):
    action: Literal["panel_run"]
    data: panel.Run


class Lock(Scope):
    action: Literal["outcome_lock"]
    data: ledger.Plan


class Record(Scope):
    action: Literal["outcome_record"]
    data: ledger.Record
    confirmed: StrictBool


class Lookup(Scope):
    action: Literal["outcome_history", "outcome_template"]
    id: ledger.ID


class Dashboard(Scope):
    action: Literal["outcome_dashboard"]


class ImportRecord(Scope):
    action: Literal["outcome_import"]
    id: ledger.ID
    file_path: Path
    confirmed: StrictBool


Operation = Annotated[
    Catalog
    | Inspect
    | Compare
    | Quick
    | Estimate
    | Execute
    | Lock
    | Record
    | Lookup
    | Dashboard
    | ImportRecord,
    Field(discriminator="action"),
]


def _raw(item):
    if not item.redacted:
        raise ValueError("请先确认图片已脱敏")
    with item.file_path.open("rb") as f:
        return f.read(note_cover.MAX_BYTES + 1)


def _attach(op):
    data = op.data.model_copy(deep=True)
    for item in op.images:
        which = item.draft
        if isinstance(op, Quick):
            if which != "A" or item.page != 1:
                raise ValueError("快速试读仅接收 A 封面")
            target = data
        else:
            draft = data.drafts().get(which)
            if not draft or item.page > len(draft.pages) + 1:
                raise ValueError("请先在对应版本的 pages 中列出内页")
            target = draft if item.page == 1 else draft.pages[item.page - 2]
        if target.image:
            raise ValueError("同一位置不能重复提供图片")
        image, _ = note_cover._image(_raw(item))
        image.thumbnail((1280, 1280))
        buf = BytesIO()
        image.save(buf, format="JPEG", quality=86)
        target.image = "data:image/jpeg;base64," + base64.b64encode(
            buf.getvalue()
        ).decode("ascii")
    limit = 2 * 1024 * 1024 if isinstance(op, Quick) else panel.MAX_BYTES
    if len(data.model_dump_json().encode()) > limit:
        raise ValueError("图片或文字总量超限，请压缩后重试")
    return data


def _compare(op):
    before, after = xhs.analyze(op.a), xhs.analyze(op.b)
    old = {f["code"] for f in before["findings"]}
    new = {f["code"] for f in after["findings"]}
    return {
        "before": before,
        "after": after,
        "lost": [
            s
            for s in before["protected"]
            if not any(s in t for t in [op.b.body, *op.b.pages])
        ],
        "gone": sorted(old - new),
        "added": sorted(new - old),
        "kept": sorted(old & new),
        "goal_changed": op.a.brief.objective != op.b.brief.objective,
    }


async def dispatch(op: Operation):
    response = Response()
    try:
        if isinstance(op, Catalog):
            return {"goals": GOALS, "entries": ENTRIES, "schema": ledger.SCHEMA}
        if isinstance(op, Inspect):
            return note_cover.inspect_cover(_raw(op))
        if isinstance(op, Compare):
            return _compare(op)
        if isinstance(op, Quick):
            return await reader.read_note(_attach(op))
        if isinstance(op, Estimate):
            return panel.prepare_panel(_attach(op))
        if isinstance(op, Execute):
            return await panel.run_panel(_attach(op))
        if isinstance(op, Dashboard):
            return ledger.dashboard(response)
        if isinstance(op, Lookup):
            if op.action == "outcome_template":
                return {"csv": ledger.template(op.id).body.decode("utf8")}
            return ledger.history(op.id, response)
        if isinstance(op, Lock):
            return ledger.lock(op.data, response)
        if not op.confirmed:
            raise ValueError("请核实来源与统计口径后再回填")
        if isinstance(op, Record):
            return ledger.record(op.data, response)
        if isinstance(op, ImportRecord):
            with op.file_path.open("rb") as f:
                return ledger.import_csv(UploadFile(f), op.id, response)
        raise ValueError("不支持的图文操作")
    except HTTPException as exc:
        raise ValueError(f"{exc.status_code} {exc.detail}") from None
    except OSError:
        raise ValueError("无法访问指定的图文材料或数据文件") from None

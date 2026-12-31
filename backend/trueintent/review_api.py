"""Review workspace shared by the Web UI and the Chrome side panel."""

import csv
import time
from io import StringIO
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import creator, creator_ledger, creator_review, preflight, xhs_api
from .campaign import freeze, settle
from .campaign_v2 import CampaignInput, SettlementInput, issue
from .decision import DecisionModel
from .delayed_feedback import DAY, Click, Snapshot, read_inputs
from .review_budget import adjust, allocate, calibrate

router = APIRouter(prefix="/api/review")
router.include_router(creator_review.router)
router.include_router(creator_ledger.router)
router.include_router(xhs_api.router)


class Budget(BaseModel):
    curves: dict[str, list[Annotated[float, Field(ge=0, le=1)]]] = Field(min_length=1, max_length=60)
    slots: int = Field(strict=True, ge=1, le=180)
    target: float = Field(gt=0, le=1)


@router.post("/allocate")
def plan(request: Budget):
    if any(not 1 <= len(row) <= 3 or row != sorted(row) for row in request.curves.values()):
        raise HTTPException(422, "每组须提供一至三个递增的覆盖概率")
    try:
        return allocate(request.curves, request.slots, request.target)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def example(hours):
    rng = np.random.default_rng(19)
    history = []
    for day in range(4):
        for j in range(4):
            for a in range(5):
                for _ in range(55):
                    t = day * DAY + int(rng.integers(0, DAY))
                    paid = t + int(rng.exponential(1.3 * DAY)) if rng.random() < 0.13 else None
                    refunded = paid + int(rng.exponential(5 * DAY)) if paid and rng.random() < 0.48 else None
                    history.append(Click(day * DAY, str(j), str(a), t, paid, refunded))
    samples = {
        "空调 · 安装服务": [
            ("基础安装免费", 180, 21, 32, 36, 2, 6, 9),
            ("明示加价清单", 156, 14, 25, 34, 1, 2, 3),
            ("安装费封顶", 204, 19, 27, 39, 3, 5, 9),
            ("送装一体", 170, 14, 20, 25, 2, 3, 6),
            ("预约上门", 195, 11, 18, 23, 1, 4, 8),
        ],
        "冰箱 · 以旧换新": [
            ("旧机抵扣", 130, 16, 21, 25, 1, 2, 4),
            ("补贴直降", 184, 14, 20, 26, 2, 4, 7),
            ("免费拆运", 170, 12, 18, 21, 2, 3, 5),
            ("换新礼包", 150, 11, 14, 18, 0, 2, 4),
        ],
        "洗衣机 · 限时促销": [
            ("满减券", 125, 9, 17, 21, 0, 3, 5),
            ("直接降价", 142, 11, 19, 25, 0, 2, 7),
            ("会员专享", 138, 7, 18, 20, 1, 2, 4),
            ("组合优惠", 190, 14, 22, 29, 2, 4, 9),
        ],
    }
    i = (24, 72, 168).index(hours)
    groups = {
        g: {row[0]: Snapshot(row[1], row[2 + i], row[5 + i]) for row in rows} for g, rows in samples.items()
    }
    return history, groups, 20 * DAY, hours


def parse(history, snapshot):
    streams = []
    for f, header in [
        (history, "start,group,arm,clicked,paid,refunded"),
        (snapshot, "start,as_of,group,arm,clicks,paid_clicks,refunded_clicks"),
    ]:
        if f.size is not None and f.size > 16 * 1024 * 1024:
            raise ValueError("单个 CSV 不能超过 16 MiB")
        stream = StringIO(f.file.read().decode("utf-8-sig"))
        columns = header.split(",")
        if next(csv.reader(stream), []) != columns:
            raise ValueError("CSV 表头应为 " + header)
        stream.seek(0)
        reader = csv.reader(stream)
        for row in reader:
            if row and (len(row) != len(columns) or not all(v.strip() for v in row[:4])):
                raise ValueError(f"第 {reader.line_num} 行存在空字段或列数不符")
            if any(len(entry) > 128 for entry in row):
                raise ValueError(f"第 {reader.line_num} 行字段长度超过 128 个字符")
        stream.seek(0)
        streams.append(stream)
    training, groups, start, cutoff = read_inputs(*streams, matched=True)
    if len(groups) > 60 or any(len(v) > 20 for v in groups.values()):
        raise ValueError("每批最多 60 组，每组最多 20 个方案")
    rows = list(training)
    history_counts = {}
    for row in rows:
        key = (row.start, row.group)
        history_counts.setdefault(key, set()).add(row.arm)
    if len(history_counts) > 300 or any(len(arms) > 20 for arms in history_counts.values()):
        raise ValueError("历史最多 300 个有效日期与分组组合，每组最多 20 个方案")
    return rows, groups, start, (cutoff - start) // 3600


@router.post("/analyze")
def analyze(
    history: Annotated[UploadFile | None, File()] = None,
    snapshot: Annotated[UploadFile | None, File()] = None,
    demo_hours: Annotated[Literal["24", "72", "168"] | None, Form()] = None,
):
    if not ((demo_hours and not history and not snapshot) or (not demo_hours and history and snapshot)):
        raise HTTPException(422, "请选择示例时点，或同时上传历史和快照 CSV")
    try:
        rows, groups, start, hours = example(int(demo_hours)) if demo_hours else parse(history, snapshot)
        if not rows:
            raise ValueError("历史中未找到合格组。每天每组至少两个方案，每个方案至少 30 次点击。")
        model = DecisionModel(rows, hours=hours, as_of=start)
        cal = calibrate(rows, hours, start)
        results = []
        for name, arms in groups.items():
            report = model.decide(arms, start=start)
            for pick in report["shortlist"]["picks"]:
                pick["coverage"] = adjust(pick["cumulative_hit"], cal["odds"])
            results.append({"name": name, "counts": arms, **report})
        return {"demo": bool(demo_hours), "hours": hours, "calibration": cal, "groups": results}
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, f"无法分析数据。{exc}") from exc


@router.post("/freeze")
def freeze_campaign(campaign: CampaignInput):
    try:
        return freeze(campaign)
    except ValueError as exc:
        if getattr(campaign, "campaign_version", None) == 2:
            raise HTTPException(422, issue(exc)) from exc
        raise HTTPException(422, str(exc)) from exc


class Reveal(BaseModel, extra="forbid"):
    campaign: CampaignInput
    saved: dict
    settlement: SettlementInput


@router.post("/settle")
def settle_campaign(request: Reveal):
    try:
        return settle(request.campaign, request.saved, request.settlement)
    except ValueError as exc:
        if getattr(request.campaign, "campaign_version", None) == 2:
            raise HTTPException(422, issue(exc)) from exc
        raise HTTPException(422, str(exc)) from exc


@router.post("/creator/compare")
def compare_content(trial: creator.Trial):
    try:
        return creator.evaluate(trial)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/creator/forecast")
def forecast_content(file: UploadFile, days: Annotated[int, Form()], target: Annotated[int, Form()]):
    try:
        raw = file.file.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("CSV 文件最大 4 MiB")
        return creator.analyze(raw.decode("utf-8-sig"),days,target)
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/creator/preflight")
def preflight_content(
    a: Annotated[str, Form(max_length=180)],
    b: Annotated[str, Form(max_length=180)],
    script: Annotated[str, Form(max_length=30000)],
    cover_a: Annotated[str, Form(max_length=100)] = "",
    cover_b: Annotated[str, Form(max_length=100)] = "",
    history: UploadFile | None = None,
):
    if not all(v.strip() for v in (a, b, script)):
        raise HTTPException(422, "请填写两版标题和脚本")
    ranking = None
    if history:
        raw = history.file.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise HTTPException(422, "历史 CSV 文件最大 4 MiB")
        try:
            ranking = preflight.rank_audiences(
                raw.decode("utf-8-sig"), int(time.time()), a, b
            )
        except (ValueError, csv.Error) as exc:
            raise HTTPException(422, str(exc)) from exc
    return {
        "a": preflight.inspect(a, cover_a, script),
        "b": preflight.inspect(b, cover_b, script),
        "drafts": preflight.drafts(script),
        "ranking": ranking,
    }

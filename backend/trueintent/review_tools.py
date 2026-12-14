"""MCP inputs for the review workspace. All computations use the Web handlers in process."""

import base64
from contextlib import ExitStack
from inspect import isawaitable
from pathlib import Path
from typing import Literal

from fastapi import UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError

from . import creator, creator_ledger as ledger, creator_review as review, review_api as api


class Inputs(BaseModel):
    model_config = {"extra": "forbid"}


class Analysis(Inputs):
    demo_hours: Literal[24, 72, 168] | None = None
    history_path: Path | None = None
    snapshot_path: Path | None = None


class CampaignFile(Inputs):
    campaign_path: Path


class SettlementFiles(CampaignFile):
    saved: dict
    settlement_path: Path


class CsvFile(Inputs):
    file_path: Path


class Forecast(CsvFile):
    days: Literal[7, 30]
    target: int = Field(strict=True, gt=0)


class Preflight(Inputs):
    a: str = Field(max_length=180)
    b: str = Field(max_length=180)
    script: str = Field(max_length=30000)
    cover_a: str = Field(default="", max_length=100)
    cover_b: str = Field(default="", max_length=100)
    history_path: Path | None = None


class Cover(review.Option):
    image: Path = Field(description="含大字的 JPEG 封面路径，最长边 1280 像素")


class Frame(review.Frame):
    image: Path = Field(description="JPEG 视频帧路径，最长边 1280 像素")


class Vision(review.Review):
    options: tuple[Cover, Cover]
    frames: list[Frame] = Field(default_factory=list, max_length=6)


class Receipt(Inputs):
    lock_id: str


class Revision(review.Revision):
    lock_id: str


def analyze(data):
    with ExitStack() as files:
        def upload(path):
            if path is None:
                return None
            return UploadFile(files.enter_context(path.open("rb")), size=path.stat().st_size)

        return api.analyze(upload(data.history_path), upload(data.snapshot_path),
                           str(data.demo_hours) if data.demo_hours is not None else None)


def freeze(data):
    return api.freeze_campaign(api.Campaign.model_validate_json(data.campaign_path.read_text("utf-8-sig")))


def settle(data):
    return api.settle_campaign(api.Reveal(
        campaign=api.Campaign.model_validate_json(data.campaign_path.read_text("utf-8-sig")),
        saved=data.saved,
        settlement=api.Settlement.model_validate_json(data.settlement_path.read_text("utf-8-sig")),
    ))


def forecast(data):
    with data.file_path.open("rb") as f:
        return api.forecast_content(UploadFile(f), data.days, data.target)


def preflight(data):
    fields = data.model_dump(exclude={"history_path"})
    if data.history_path is None:
        return api.preflight_content(**fields)
    with data.history_path.open("rb") as f:
        return api.preflight_content(**fields, history=UploadFile(f))


def vision(data):
    fields = data.model_dump()
    for item in (*fields["options"], *fields["frames"]):
        with item["image"].open("rb") as f:
            raw = f.read(1_125_000)
        if len(raw) == 1_125_000:
            raise ValueError("单张 JPEG 转为数据 URL 后不能超过 150 万字符")
        item["image"] = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
    return review.vision(review.Review.model_validate(fields))


def import_results(data):
    with data.file_path.open("rb") as f:
        return ledger.import_results(UploadFile(f))


def revise(data):
    return review.revise(data.lock_id, review.Revision(**data.model_dump(exclude={"lock_id"})))


ACTIONS = {
    "trueintent_review_analyze": (Analysis, analyze, "用已成熟历史与快照 CSV 预测 14 天净率和名单覆盖率。示例仅填 demo_hours。"),
    "trueintent_review_allocate": (api.Budget, api.plan, "按各组累积覆盖率曲线、总名额和目标覆盖率分配复核预算。"),
    "trueintent_campaign_freeze": (CampaignFile, freeze, "读取家电活动第 3 天 JSON，返回预测与摘要。原样保存结果供结算。"),
    "trueintent_campaign_settle": (SettlementFiles, settle, "用原快照、已保存预测和第 14 天结算 JSON 核对净贡献与错选损失。"),
    "trueintent_creator_compare": (creator.Trial, api.compare_content, "按去重曝光人数比较随机 A/B，返回主指标选择、差值区间和反向指标。"),
    "trueintent_creator_forecast": (Forecast, forecast, "按账号和形式回测作品 CSV，从首日播放预测第 7 或 30 天播放。"),
    "trueintent_creator_preflight": (Preflight, preflight, "核查标题和封面文字中的数字与脚本，提取改稿原句，可选历史 CSV。"),
    "trueintent_creator_vision": (Vision, vision, "向指定模型发送两张 JPEG、脚本及可选帧。封面盲评 3 次，joint 联合评估 5 次。"),
    "trueintent_creator_lock": (ledger.Plan, ledger.lock, "写入发布前的单变量随机实验计划和预测，返回不可改写的 lock_id。"),
    "trueintent_creator_template": (Receipt, lambda d: {"csv": ledger.template(d.lock_id).body.decode()}, "按 lock_id 生成第 7 天结果 CSV 模板。"),
    "trueintent_creator_import": (CsvFile, import_results, "按锁定编号批量回填已满 7 天的 CSV。冲突时整批回滚。"),
    "trueintent_creator_dashboard": (Inputs, lambda _: ledger.dashboard(), "读取当前数据库的实验记录、失误编号和分组校准统计。"),
    "trueintent_creator_failures": (Inputs, lambda _: {"cases": ledger.failures()}, "导出已结算失误的可重放判定样本。"),
    "trueintent_creator_revise": (Revision, revise, "向指定模型提交失误版、胜版及脚本，改稿并换序复测，保留原实验。"),
}

TOOLS = [
    {"name": name, "description": description, "inputSchema": model.model_json_schema()}
    for name, (model, _, description) in ACTIONS.items()
]


async def call(name, args):
    model, handler, _ = ACTIONS[name]
    try:
        result = handler(model.model_validate(args))
        if isawaitable(result):
            result = await result
        return jsonable_encoder(result)
    except ValidationError as exc:
        # Never echo the source document or provider credentials into the tool transcript.
        error = exc.errors(include_input=False)[0]
        field = ".".join(map(str, error["loc"])) or "参数"
        raise ValueError(f"{field}: {error['msg']}") from exc

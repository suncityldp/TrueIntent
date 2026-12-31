"""Opt-in, uncached reader paths and counterbalanced comparisons for image notes."""

from __future__ import annotations

import hashlib
import json
from itertools import product
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field, StrictBool, ValidationError

from .creator_review import JPEG, Choice, Record, Short, reviewer
from .models import Provider
from .preflight import normalize
from .xhs import Note, assess, inspect_claims
from .xhs_goals import ENTRIES, GOALS, Entry, Goal
from .xhs_reader import SYSTEM, _no_secrets, prompt, thumbnail

router = APIRouter(prefix="/creator/xhs/panel")
HEADERS = {"Cache-Control": "no-store"}
MAX_BYTES = 40 * 1024 * 1024
ORDERS = ("AB", "BA")
CARD = """只看眼前卡片，以当前读者的实际需要决定是否点开。未附图不能推断视觉效果。quote 只摘录当前标题或封面上的连续原文，无法定位留空。
decision 只能是 open（点开）或 skip（划走）。返回 {"decision":"open","expectation":"最希望确认什么","hesitation":"担心什么","reason":"选择理由","quote":"原文"}。"""
PAGE = """你已点开，只看到这一段或这一张内页和之前的印象。不要猜测未看到的内容。根据阅读任务选择继续、停下，或在最后读完。指出本页新增信息、跳跃、重复或疑问。quote 只能摘录当前这页或这段的连续原文，不能引用之前的内容，找不到留空。retelling 用自己的话复述已知事实和限制，不能把期望当作事实。action 表示此刻最想做的一件事，允许不行动。
decision 只能是 continue（继续）、stop（主动停止）、finish（已读完）。action 只能是收藏、评论、分享、关注、纳入备选、咨询、预约、到店、购买、不行动之一。
返回 {"decision":"continue","reason":"依据与感受","quote":"原文","retelling":"我现在知道什么，还缺什么","action":"不行动"}。"""
VOTE = """现在独立核对两条模拟阅读记录。按目标和读者任务比较实际表现，考虑读者期待、是否继续、关键事实和行动。没有阅读的内容一律未知，不能根据展示位置或字数决定。选择更值得继续测试的方案序号。证据不够、两者相当或都不符合时选0。只返回 {"pick":0,"reason":"结合实际可见内容和疑虑说明理由"}，pick 只能为整数1、2或0。"""
CROSS = """只比较两张卡片，基于当前读者任务，选择更愿意点开的卡片序号。不推断正文。都不点、没有差异或无法判断选0。只返回 {"pick":0,"reason":"具体理由"}，pick 只能为整数1、2或0。"""
# The action list is constant across goals. The author's desired outcome is
# withheld from all reading prompts, including the final page.
ACTIONS = {
    "save": "收藏",
    "comment": "评论",
    "share": "分享",
    "follow": "关注",
    "consider": "纳入备选",
    "consult": "咨询",
    "book": "预约",
    "visit": "到店",
    "buy": "购买",
}
DECISIONS = {
    "open": "点开",
    "skip": "划走",
    "continue": "继续",
    "stop": "停下",
    "finish": "读完",
}


class Page(Record):
    text: str = Field(default="", max_length=3000)
    image: JPEG | None = None


class Draft(Record):
    title: str = Field(min_length=1, max_length=180)
    cover_text: str = Field(default="", max_length=1500)
    body: str = Field(min_length=1, max_length=20000)
    image: JPEG | None = None
    pages: list[Page] = Field(default_factory=list, max_length=12)

    def segments(self):
        """The opening never contains the next paragraph. No lookahead on stop."""
        first = self.body.splitlines()[0][:240]
        yield "正文首段", first, None, None, 0
        for i, page in enumerate(self.pages, 1):
            yield f"图 {i + 1} · 内页 {i}", page.text, page.image, i + 1, 0
        rest = self.body[len(first) :].strip()
        if rest:
            yield "正文余文", rest, None, None, len(self.body) - len(rest)


class Panel(Record):
    a: Draft
    b: Draft | None = None
    personas: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(
        min_length=1, max_length=4
    )
    goal: Goal = "general"
    guard: Goal | None = None
    entry: Entry = "unknown"
    query: str = Field(default="", max_length=160)
    mode: Literal["assisted", "natural"] = "assisted"
    cross: StrictBool = False
    provider: Provider | None = None

    def drafts(self):
        return {"A": self.a, "B": self.b} if self.b else {"A": self.a}

    def context(self, persona):
        context = {"persona": persona, "entry": ENTRIES[self.entry]}
        if self.entry == "search":
            context["query"] = self.query
        return context


class Run(Panel):
    consent: StrictBool
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    provider: Provider


class CardReply(Record):
    decision: Literal["open", "skip"]
    expectation: Short
    hesitation: Short
    reason: Short
    quote: str = Field(max_length=500)


class PageReply(Record):
    decision: Literal["continue", "stop", "finish"]
    reason: Short
    quote: str = Field(max_length=500)
    retelling: Short
    action: Literal[
        "收藏",
        "评论",
        "分享",
        "关注",
        "纳入备选",
        "咨询",
        "预约",
        "到店",
        "购买",
        "不行动",
    ]


class Vote(Record):
    pick: Choice
    reason: Short


def _factor(panel):
    a, b = panel.a, panel.b
    if b is None:
        return "single"
    assisted = panel.mode == "assisted"
    changed = []
    if normalize(a.title) != normalize(b.title):
        changed.append("title")
    if (a.image != b.image) or (assisted and a.cover_text != b.cover_text):
        changed.append("cover")

    def contents(d):
        return d.body, [(p.image, p.text if assisted else "") for p in d.pages]

    if contents(a) != contents(b):
        changed.append("body")
    if not changed:
        raise HTTPException(422, "两版的可见内容相同，请更换版本或取消对比")
    if panel.cross and changed != ["title", "cover"]:
        raise HTTPException(422, "交叉比较需要标题和封面都改变，且正文和内页相同")
    return changed[0] if len(changed) == 1 else "bundle"


def prepare_panel(data: Panel):
    """Validate and sanitize every possible page before the first billable call."""
    if data.guard and data.guard in {"general", data.goal}:
        raise HTTPException(422, "保护指标需与主要目标不同，并指明具体结果")
    if data.entry == "search" and not data.query:
        raise HTTPException(422, "搜索场景需要填写本轮查询词")
    if data.cross and not data.b:
        raise HTTPException(422, "交叉比较需要两版素材")
    if len({normalize(p) for p in data.personas}) != len(data.personas):
        raise HTTPException(422, "请合并重复的模拟读者")
    config = data.provider
    payload = data.model_dump(exclude={"provider", "consent", "fingerprint"})
    if config:
        try:
            url = httpx.URL(config.base_url)
        except httpx.InvalidURL:
            raise HTTPException(422, "请核对模型服务地址") from None
        if (
            url.scheme not in {"http", "https"}
            or not url.host
            or url.userinfo
            or url.query
            or url.fragment
            or not config.chat_model.strip()
        ):
            raise HTTPException(422, "请核对聊天模型和服务地址，不要在地址中携带凭据")
        payload["provider"] = config.model_dump(
            include={
                "chat_model",
                "base_url",
                "temperature",
                "request_timeout_seconds",
                "enable_vision",
                "call_budget",
            }
        )
        _no_secrets(
            {
                "model": config.chat_model,
                "query": data.query,
                **{str(i): p for i, p in enumerate(data.personas)},
            },
            config,
        )
    digest = hashlib.sha256(
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
    calls = images = covers = 0
    for draft in data.drafts().values():
        if config:
            _no_secrets(
                {
                    "title": draft.title,
                    "body": draft.body,
                    "cover": draft.cover_text,
                    **{str(i): p.text for i, p in enumerate(draft.pages)},
                },
                config,
            )
        for item in (draft, *draft.pages):
            if item.image:
                if config and not config.enable_vision:
                    raise HTTPException(
                        422, "发送图片前请确认所选模型支持读图并启用读图"
                    )
                item.image = thumbnail(item.image)
                images += 1
            elif data.mode == "natural":
                raise HTTPException(422, "自然看图需要上传封面及所有内页图片")
            elif isinstance(item, Page) and not item.text:
                raise HTTPException(422, "内页需要提供文字或图片")
        covers += int(bool(draft.image))
        calls += 1 + sum(1 for _ in draft.segments())
    extra = (2 if data.b else 0) + (8 if data.cross else 0)
    count = len(data.personas)
    maximum = (calls + extra) * count
    return {
        "factor": _factor(data),
        "fingerprint": digest,
        "max_calls": maximum,
        "max_images": (images + extra * covers) * count,
        "budget_ok": not config
        or config.call_budget is None
        or config.call_budget >= maximum,
    }


class _Unavailable(Exception):
    """A sanitized failure. Preserve earlier responses and stop the remaining spend."""


class _Session:
    def __init__(self, request, data, client, estimate):
        self.request = request
        self.data = data
        self.client = client
        self.estimate = estimate
        self.calls = 0
        self.images = 0
        self.error = ""

    async def ask(self, schema, instruction, material, images=()):
        if self.error:
            raise _Unavailable(self.error)
        if self.request is not None and await self.request.is_disconnected():
            raise HTTPException(499, "试读已取消")
        if (
            self.calls >= self.estimate["max_calls"]
            or self.images + len(images) > self.estimate["max_images"]
        ):
            raise HTTPException(422, "已达到本次确认的请求范围")
        self.calls += 1
        self.images += len(images)
        try:
            raw, _, _ = await self.client.chat_json_raw(
                SYSTEM,
                prompt(instruction, material),
                use_cache=False,
                image_data_urls=images or None,
            )
            result = schema.model_validate(raw)
            _no_secrets(
                {k: str(v) for k, v in result.model_dump().items()}, self.data.provider
            )
            return result
        except httpx.TimeoutException:
            self.error = "模型超时，已停止后续请求"
        except httpx.HTTPStatusError as exc:
            self.error = f"模型服务返回 HTTP {exc.response.status_code}，已停止后续请求"
        except (httpx.RequestError, ValueError):
            self.error = "请求失败或回复格式不符，已停止后续请求"
        raise _Unavailable(self.error)


def _card(mode, title, cover, images):
    item = {"title": title}
    if mode == "assisted":
        item["cover_text"] = cover.cover_text
    if cover.image:
        images.append(cover.image)
        item["image_index"] = len(images)
    return item


def _step(stage, reply, anchors):
    location = None
    for source, page, text, offset in anchors:
        if reply.quote and reply.quote in text:
            start = offset + text.index(reply.quote)
            location = {
                "source": source,
                "page": page,
                "start": start,
                "end": start + len(reply.quote),
            }
            break
    return {
        "stage": stage,
        "decision": DECISIONS[reply.decision],
        "reason": reply.reason,
        "quote": reply.quote if location else "",
        "location": location,
        "verified": location is not None,
    }


def _check_path(draft, path, read):
    # Local checking may consult the author's confirmed transcription. The reader
    # never sees that text for natural image trials. Only reached pages count.
    if not all(s["verified"] for s in path["steps"]):
        return "有引文无法在当时可见的文字中定位，图片需对照原图核实"
    if path["status"] == "skipped":
        return ""
    body = "\n".join(read).strip()
    if not body:
        return "没有可核对的已读内容"
    if inspect_claims(path["retelling"], "", body)["unmatched"]:
        return "复述中的数量或单位缺少已读材料支持"
    # Include subsequent page transcriptions without changing the public note length limit.
    note = Note(title=draft.title, cover_text=draft.cover_text, body=draft.body)
    read_note = note.model_copy(update={"body": body})
    # A matching price may describe the wrong number of people, day or service.
    retold = read_note.model_copy(update={"title": path["retelling"], "cover_text": ""})
    if any(
        f["category"] == "condition" and f["severity"] == "risk"
        for f in assess(retold)["findings"]
    ):
        return "读者复述的计价方式或适用条件可能与原文不符"
    issues = assess(read_note)["findings"]
    if any(
        f["severity"] == "risk"
        and (
            f["area"] in {"title", "cover"}
            or f["category"] in {"promise", "condition", "hype"}
        )
        for f in issues
    ):
        return "标题、封面或正文的承诺与条件需要人工核实"
    return ""


async def _read(session, context, label, draft):
    mode = session.data.mode
    path = {
        "variant": label,
        "status": "incomplete",
        "expectation": "",
        "hesitation": "",
        "action": "",
        "retelling": "",
        "steps": [],
        "error": "",
    }
    try:
        images = []
        card = _card(mode, draft.title, draft, images)
        first = await session.ask(CardReply, CARD, {**context, "card": card}, images)
        path.update(expectation=first.expectation, hesitation=first.hesitation)
        path["steps"].append(
            _step(
                "图 1 · 标题与封面",
                first,
                (("title", None, draft.title, 0), ("cover", 1, draft.cover_text, 0)),
            )
        )
        if first.decision == "skip":
            path.update(status="skipped", action="不行动")
            path["error"] = _check_path(draft, path, [])
            return path
        read = []
        segments = list(draft.segments())
        for index, (stage, text, image, page, offset) in enumerate(segments):
            read.append(text)
            last = index + 1 == len(segments)
            material = {
                **context,
                "title": draft.title,
                "expectation": first.expectation,
                "hesitation": first.hesitation,
                "previous": path["retelling"],
                "stage": stage,
                "last": last,
            }
            if not image or mode == "assisted":
                material["text"] = text
            reply = await session.ask(
                PageReply, PAGE, material, [image] if image else []
            )
            path.update(retelling=reply.retelling, action=reply.action)
            path["steps"].append(
                _step(stage, reply, (("page" if page else "body", page, text, offset),))
            )
            if reply.decision != "continue" or last:
                path["status"] = (
                    "completed" if last and reply.decision != "stop" else "stopped"
                )
                if reply.decision == "continue":
                    path["steps"][-1]["decision"] = "读完，仍想继续"
                break
        path["error"] = _check_path(draft, path, read)
    except _Unavailable as exc:
        path["error"] = str(exc)
    return path


async def _compare(session, context, paths, *, factor=None, fixed=None):
    """Independent contexts, using presentation position only on the wire."""
    drafts = session.data.drafts()
    card_only = bool(factor) or session.data.goal == "open"
    votes = []
    for order in ORDERS:
        versions = []
        images = []
        for key in order:
            # In a title intervention only the cover is fixed, and vice versa.
            title = drafts[fixed if factor == "cover" else key].title
            cover = drafts[fixed if factor == "title" else key]
            card = _card(session.data.mode, title, cover, images)
            if not card_only:
                path = paths[key]
                card["path"] = {
                    k: path[k]
                    for k in (
                        "status",
                        "expectation",
                        "hesitation",
                        "action",
                        "retelling",
                        "steps",
                    )
                }
            versions.append(card)
        payload = {**context, "options": versions}
        if not card_only:
            payload["objective"] = GOALS[session.data.goal]
        try:
            vote = await session.ask(
                Vote, CROSS if card_only else VOTE, payload, images
            )
        except _Unavailable as exc:
            return {
                "votes": votes,
                "pick": None,
                "status": "incomplete",
                "reason": str(exc),
            }
        votes.append(
            {
                "order": order,
                "pick": order[vote.pick - 1] if vote.pick else None,
                "reason": vote.reason,
            }
        )
    a, b = [row["pick"] for row in votes]
    if not a or not b:
        return {
            "votes": votes,
            "pick": None,
            "status": "abstained",
            "reason": "至少一轮选择都不选或难以判断",
        }
    if a != b:
        return {
            "votes": votes,
            "pick": None,
            "status": "reversed",
            "reason": "换序后偏好发生反转",
        }
    return {
        "votes": votes,
        "pick": a,
        "status": "stable",
        "reason": "两轮均偏好同一方案",
    }


def _expressed(path, goal):
    if goal == "open":
        return path["status"] in {"stopped", "completed"}
    if goal == "understand":
        return path["status"] == "completed" and not path["error"]
    return goal in ACTIONS and path["action"] == ACTIONS[goal]


def _block_pick(session, path, other):
    goal = session.data.goal
    if goal in {"general", "reach", "awareness"}:
        return "当前目标需要确认具体行动或另做受众观测"
    if goal == "open" and session.estimate["factor"] == "body":
        return "卡片相同，不能根据正文差异判断哪一版更值得点开"
    if path["status"] == "skipped":
        return "该读者没有点开入选版本"
    if path["status"] != "completed" and goal != "open":
        return "入选版本的阅读中途停止，尚不能判断整体效果"
    if not _expressed(path, goal):
        return "模拟读者没有表达目标行动"
    guard = session.data.guard
    if guard and _expressed(other, guard) and not _expressed(path, guard):
        return f"另一版出现了「{GOALS[guard]}」的线索，入选版没有。保护指标可能受损，暂缓选择"
    return ""


async def _person(session, persona):
    context = session.data.context(persona)
    paths = {
        label: await _read(session, context, label, draft)
        for label, draft in session.data.drafts().items()
    }
    result = {
        "persona": persona,
        "paths": list(paths.values()),
        "votes": [],
        "cross": [],
        "status": "single",
        "pick": None,
        "reason": "单篇试读，不作版本排名",
    }
    errors = [p["error"] for p in paths.values() if p["error"]]
    if session.error:
        result.update(status="incomplete", reason=session.error)
    elif not session.data.b:
        if errors:
            result.update(status="insufficient", reason=errors[0])
    elif all(p["status"] == "skipped" for p in paths.values()):
        result.update(status="abstained", reason="两版都没有点开")
    elif errors:
        # Do not feed an ungrounded quote or retelling into another assessment.
        result.update(status="insufficient", reason=errors[0])
    else:
        result.update(await _compare(session, context, paths))
        if result["pick"]:
            other = "B" if result["pick"] == "A" else "A"
            reason = _block_pick(session, paths[result["pick"]], paths[other])
            if reason:
                result.update(status="insufficient", pick=None, reason=reason)
    if session.data.cross and not session.error:
        for factor, fixed in product(("title", "cover"), "AB"):
            row = await _compare(session, context, paths, factor=factor, fixed=fixed)
            result["cross"].append({"factor": factor, "fixed": fixed, **row})
            if session.error:
                result.update(status="incomplete", pick=None, reason=session.error)
                break
    return result


async def _run(session):
    data = session.data
    rows = [await _person(session, p) for p in data.personas]
    stats = {
        key: sum(row["status"] == key for row in rows)
        for key in (
            "stable",
            "reversed",
            "abstained",
            "incomplete",
            "insufficient",
            "single",
        )
    }
    stats["valid"] = stats.pop("stable")
    picks = {r["pick"] for r in rows}
    pick = None
    if session.error:
        reason = session.error
    elif not data.b:
        reason = "单篇试读，请逐位查看停留位置、复述和疑虑"
    elif stats["valid"] != len(rows):
        reason = "存在换序反转、弃权或依据不足，暂缓选版"
    elif len(rows) < 2:
        reason = "只有一种模拟读者，保留其偏好，暂缓整体选版"
    elif len(picks) > 1:
        reason = "不同读者的选择不一致，建议分别核对需求和适用条件"
    else:
        pick = rows[0]["pick"]
        reason = "各模拟读者换序后仍偏好同一版，建议优先验证。不能据此推算真人行为"
        if session.estimate["factor"] == "bundle":
            reason += "。多项同时变更，仅比较整套方案"
    return {
        **session.estimate,
        "calls": session.calls,
        "images": session.images,
        "model": data.provider.chat_model,
        "goal": data.goal,
        "guard": data.guard,
        "guard_note": f"保护指标「{GOALS[data.guard]}」待观测，试读只能发现潜在冲突，不能证明没有损失。"
        if data.guard
        else "",
        "entry": data.entry,
        "mode": data.mode,
        "pick": pick,
        "reason": reason,
        "summary": stats,
        "results": rows,
    }


async def _request(request, schema):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "试读请求超过 40 MiB，请压缩图片", headers=HEADERS)
        raw.extend(chunk)
    try:
        return schema.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(
            422,
            "请核对试读材料、读者、入口、目标和发送确认。支持 1 至 4 位读者，每版最多 12 张内页",
            headers=HEADERS,
        ) from None


@router.post("/estimate")
async def estimate(request: Request):
    data = await _request(request, Panel)
    return JSONResponse(prepare_panel(data), headers=HEADERS)


@router.post("/run")
async def run(request: Request):
    data = await _request(request, Run)
    return JSONResponse(await run_panel(data, request), headers=HEADERS)


async def run_panel(data: Run, request: Request | None = None):
    """HTTP and stdio share all authorization, material and budget checks."""
    if not data.consent:
        raise HTTPException(422, "请先确认将本次脱敏素材发给所选模型")
    plan = prepare_panel(data)
    if plan["fingerprint"] != data.fingerprint:
        raise HTTPException(409, "材料或模型配置已变更，请重新估算并确认")
    async with reviewer(data.provider, plan["max_calls"]) as client:
        return await _run(_Session(request, data, client, plan))

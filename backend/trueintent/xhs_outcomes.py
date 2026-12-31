"""Versioned, append-only outcomes for Xiaohongshu notes. Never modify the video ledger."""

import csv
import hashlib
import json
import time
from collections import Counter, defaultdict
from io import StringIO
from statistics import median
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import __version__, creator, storage
from .preflight import normalize
from .xhs_goals import Entry, Goal

router = APIRouter(prefix="/creator/xhs/outcomes")
SCHEMA = "xhs-outcomes-v1"
NO_STORE = {"Cache-Control": "no-store"}
Label = Annotated[str, Field(min_length=1, max_length=120)]
Description = Annotated[str, Field(min_length=1, max_length=300)]
ID = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
PP = Annotated[float, Field(ge=0, le=100)]
Timestamp = Annotated[int, Field(ge=10**8, lt=10**10)]
# Scope includes the decision thresholds: a change to the minimum gain may
# turn a formerly conclusive experiment into an unresolved one.
SCOPE = (
    "account",
    "mode",
    "goal",
    "entry",
    "traffic",
    "audience",
    "factor",
    "method",
    "rule_version",
    "unit",
    "denominator",
    "definition",
    "window_days",
    "guard",
    "max_loss_pp",
    "min_gain_pp",
    "min_per_arm",
)


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf8")).hexdigest()


def _require(ok, message, status=422):
    if not ok:
        raise HTTPException(status, message, headers=NO_STORE)


class Input(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, allow_inf_nan=False
    )


class Revision(Input):
    title: str = Field(min_length=1, max_length=180)
    cover_text: str = Field(default="", max_length=1500)
    body: str = Field(min_length=1, max_length=20000)
    asset_hashes: list[Annotated[str, Field(pattern=r"^(?:[A-Fa-f0-9]{64})?$")]] = (
        Field(default_factory=list, max_length=100)
    )

    def snapshot(self):
        _require(all(self.asset_hashes[1:]), "只有首项可用空字符串表示未提供封面图。")
        images = [s.lower() for s in self.asset_hashes]
        parts = {
            "title": _digest(self.title),
            "cover": _digest([self.cover_text, images[0] if images else ""]),
            "body": _digest([self.body, images[1:]]),
        }
        return {
            "title": self.title[:60],
            "hash": _digest(parts),
            "parts": parts,
            "asset_hashes": images,
        }


class Plan(Input):
    mode: Literal["observation", "random"]
    account: Label
    audience: str = Field(min_length=1, max_length=160)
    goal: Goal
    entry: Entry
    traffic: Literal["organic", "paid", "mixed", "unknown"] = "unknown"
    unit: Literal["people", "events"]
    denominator: Literal["readers", "exposed", "assigned", "eligible", "participants"]
    definition: Description
    window_days: int = Field(ge=1, le=365)
    guard: str = Field(default="", max_length=160)
    max_loss_pp: PP = 0
    min_gain_pp: PP = 0
    min_per_arm: int = Field(default=1, ge=1, le=10**12)
    factor: Literal["title", "cover", "body", "bundle"]
    prediction: Literal["A", "B"] | None = None
    reason: Description
    method: str = Field(default="编辑判断", min_length=1, max_length=160)
    confirmed: bool
    randomized: bool = False
    a: Revision
    b: Revision | None = None
    parent_id: ID | None = None

    def snapshot(self):
        _require(self.confirmed, "请先确认目标、统计口径和脱敏素材。")
        _require(self.goal != "general", "请先确定要观察的具体行动。")
        if self.mode == "random":
            _require(
                self.randomized and self.b and self.factor != "bundle",
                "随机试验须提供两版并确认按用户等量随机、只改一项。",
            )
            _require(
                self.unit == "people" and self.denominator == "assigned",
                "随机试验分母必须是所有合格分流用户，动作按人数去重。",
            )
        else:
            _require(
                not self.randomized and self.denominator != "assigned",
                "自然观察不能采用随机分流口径。",
            )
            expected = {
                "open": {"exposed"},
                "reach": {"eligible", "exposed"},
                "follow": {"eligible"},
                "understand": {"participants"},
                "awareness": {"participants"},
            }
            _require(
                self.goal not in expected or self.denominator in expected[self.goal],
                "打开按曝光，触达按合格或曝光人群，新增关注按未关注读者，理解与认知按参与人群统计。",
            )
        a, b = self.a.snapshot(), self.b.snapshot() if self.b else None
        if b:
            changed = {k for k in a["parts"] if a["parts"][k] != b["parts"][k]}
            _require(changed, "两版素材相同，请核对改动。")
            _require(
                self.factor == "bundle" or changed == {self.factor},
                "实际改动与选定因素不符，请核对标题、封面和正文配图。",
            )
        else:
            _require(
                self.prediction is None and self.factor == "bundle",
                "单稿只能记录整体观察，不能预测两版胜负。",
            )
        return {
            **self.model_dump(exclude={"a", "b"}),
            "a": a,
            "b": b,
            "schema": SCHEMA,
            "rule_version": f"{__version__}/{SCHEMA}",
        }


class Counts(Input):
    base: creator.Count | None = None
    actions: creator.Count | None = None
    guard: creator.Count | None = None


class Record(Input):
    id: ID
    post_id: Label
    source: Description
    published_at: Timestamp
    window_end: Timestamp
    b_post_id: Label | None = None
    b_published_at: Timestamp | None = None
    b_window_end: Timestamp | None = None
    a: Counts
    b: Counts | None = None
    complete: bool
    disjoint: bool = False

    def validate_window(self, item, now):
        plan = item["plan"]
        _require(
            self.window_end - self.published_at == plan["window_days"] * creator.DAY,
            "请按锁定的天数回填同一观察窗口，时间使用 Unix 秒。",
        )
        _require(self.window_end <= now, "观察窗口还没结束。")
        if self.b_post_id or self.b_published_at or self.b_window_end:
            _require(
                plan["mode"] == "observation"
                and self.b
                and self.b_post_id
                and self.b_published_at
                and self.b_window_end,
                "仅双稿观察支持另填 B 作品编号和完整窗口。",
            )
            _require(
                self.b_window_end - self.b_published_at
                == plan["window_days"] * creator.DAY
                and self.b_window_end <= now,
                "请按相同天数提供已结束的 B 版窗口。",
            )
            _require(
                normalize(self.post_id) != normalize(self.b_post_id)
                or self.b_published_at >= self.window_end
                or self.b_window_end <= self.published_at,
                "同一作品前后对照的观察窗口不能重叠。",
            )
        if plan["mode"] == "random":
            _require(
                self.published_at >= item["locked_at"], "随机试验必须在发布前锁定。"
            )
        _require(
            (self.b is None) == (plan["b"] is None), "回填版本数与已锁定版本不符。"
        )
        for label, arm in (("A", self.a), ("B", self.b)):
            if arm is None:
                continue
            _require(plan["guard"] or arm.guard is None, "未预设保护指标，请留空。")
            if self.complete:
                _require(
                    arm.base is not None
                    and arm.actions is not None
                    and (not plan["guard"] or arm.guard is not None),
                    f"{label} 版缺少分母或动作数。数据不全时请暂存为未决。",
                )
            if arm.base is not None:
                for count in (arm.actions, arm.guard):
                    if count is not None:
                        _require(
                            arm.base > 0 or count == 0,
                            f"{label} 版分母为零，不能有动作。",
                        )
                        _require(
                            plan["unit"] != "people" or count <= arm.base,
                            f"{label} 版去重人数不能超过分母。",
                        )


def _rates(record, key, interval):
    def rate(arm):
        if not arm or not arm.base or getattr(arm, key) is None:
            return None
        return 1000 * getattr(arm, key) / arm.base

    a, b = rate(record.a), rate(record.b)
    delta = None if a is None or b is None else b - a
    low = high = None
    if interval:
        result = creator.compare(
            getattr(record.a, key), record.a.base, getattr(record.b, key), record.b.base
        )
        low, high = [1000 * x for x in result["interval"]]
    return {"rate_a": a, "rate_b": b, "delta": delta, "low": low, "high": high}


def _measure(plan, record):
    """Use all assigned people. Only credible random binary outcomes get intervals."""
    primary = _rates(record, "actions", False)
    guard = _rates(record, "guard", False) if plan["guard"] else None

    def report(status, reason, winner=None):
        return {
            "record": record.model_dump(),
            "primary": primary,
            "guard": guard,
            "status": status,
            "reason": reason,
            "winner": winner,
        }

    if not record.complete:
        return report(
            "incomplete",
            "数据尚未完整，只展示已填计数和可算的比率。可在同一窗口补齐缺项。",
        )
    if plan["mode"] == "observation":
        return report(
            "observation",
            "自然观察只描述结果，不能排除发布时间、人群或投放差异，不选胜者。",
        )
    a, b = record.a.base, record.b.base
    if not record.disjoint:
        return report("invalid", "未确认用户互斥、无跨组曝光，无法判定改动效果。")
    if not a or not b:
        return report("unresolved", "分母为零，无法比较两组。")
    if (a - b) ** 2 > 3.291**2 * (a + b):
        return report("invalid", "分流人数偏离约定的 1 比 1，先核对分流和漏记。")
    if min(a, b) < plan["min_per_arm"]:
        return report("unresolved", "未达到预定的每组样本量。")
    primary = _rates(record, "actions", True)
    if guard:
        guard = _rates(record, "guard", True)
    # Thresholds entered in percentage points; all rates here are per 1,000.
    if primary["low"] <= 0 <= primary["high"]:
        return report("unresolved", "主指标差值的 95% 区间包含零，暂缓选版。")
    better_b = primary["low"] > 0
    lower_gain = primary["low"] if better_b else -primary["high"]
    if lower_gain < plan["min_gain_pp"] * 10:
        return report("unresolved", "主指标改善的区间下界未达到预设的最小收益。")
    if guard:
        lower_guard = guard["low"] if better_b else -guard["high"]
        if lower_guard < -plan["max_loss_pp"] * 10:
            return report(
                "unresolved", "无法排除保护指标损失超出预设容忍度，暂缓选版。"
            )
    winner = "B" if better_b else "A"
    if not plan["prediction"]:
        return report("abstained", "发布前未选版，结果不计入方向命中率。", winner)
    if winner == plan["prediction"]:
        return report("hit", "主指标达到门槛，结果支持发布前的选择。", winner)
    return report(
        "miss",
        "结果与原预测相反。核对素材版本、受众和入口，找出误读点，再锁定新一轮单项改动。",
        winner,
    )


def _scope(plan):
    return tuple(plan[k] for k in SCOPE)


def _groups(items):
    buckets = defaultdict(list)
    for item in items:
        buckets[_scope(item["plan"])].append(item)
    for key, group in buckets.items():
        scope = dict(zip(SCOPE, key, strict=True))
        outcomes = [row["outcome"] for row in group if row["outcome"]]
        counts = Counter(o["status"] for o in outcomes)
        observations = [
            o["primary"]["rate_a"]
            for o in outcomes
            if o["status"] == "observation"
            and o["record"]["b"] is None
            and o["primary"]["rate_a"] is not None
        ]
        settled = len(outcomes) - counts["incomplete"]
        decided = counts["hit"] + counts["miss"]
        abstained = counts["abstained"]
        unresolved = len(group) - decided - abstained - counts["observation"]
        hit_rate = counts["hit"] / decided if decided else None
        if scope["mode"] == "observation":
            advice = "只复盘同口径下的自然表现，不能当成随机试验或预测命中。"
        elif not decided:
            advice = "暂无可核验的方向预测，不能推断账号效果。"
        elif counts["miss"]:
            advice = "优先复查判断失误的原稿与对照稿。历史命中率不能当作用户行动概率。"
        else:
            advice = "仅描述该账号已判明方向的试验，不外推到新笔记。"
        yield {
            **scope,
            "total": len(group),
            "settled": settled,
            "decided": decided,
            "hits": counts["hit"],
            "misses": counts["miss"],
            "abstained": abstained,
            "no_pick_rate": sum(row["plan"]["prediction"] is None for row in group)
            / len(group)
            if scope["mode"] == "random"
            else None,
            "unresolved": unresolved,
            "invalid": counts["invalid"],
            "pending": len(group) - settled,
            "hit_rate": hit_rate,
            "observations": len(observations),
            "median_per_thousand": median(observations) if observations else None,
            "advice": advice,
        }


def _init(db):
    # Versioned side table, independent of the existing creator_trials CSV columns.
    db.execute("""CREATE TABLE IF NOT EXISTS xhs_outcomes_v1 (
        id TEXT PRIMARY KEY, account TEXT NOT NULL, post_id TEXT,
        frozen TEXT NOT NULL, digest TEXT NOT NULL, history TEXT NOT NULL
    )""")


def _unpack(row):
    _require(row, "找不到图文记录。", 404)
    try:
        return _verify_row(row)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            409, "图文复盘记录格式损坏，请核对本地数据。", headers=NO_STORE
        ) from exc


def _verify_row(row):
    lock_id, account, post_id, raw, digest, history = row
    item = json.loads(raw)
    _require(
        item["id"] == lock_id
        and _digest(item) == digest
        and normalize(item["plan"]["account"]) == account,
        "原计划摘要不符，已停止读取。",
        409,
    )
    previous = digest
    outcome = None
    events = json.loads(history)
    for event in events:
        _require(
            _digest([previous, event["outcome"]]) == event["digest"],
            "回填记录摘要不符，已停止读取。",
            409,
        )
        previous = event["digest"]
        outcome = event["outcome"]
    _require(
        (normalize(outcome["record"]["post_id"]) if outcome else None) == post_id,
        "作品编号校验失败。",
        409,
    )
    return {**item, "digest": digest, "outcome": outcome, "revision": len(events)}


def _read(db, lock_id):
    return _unpack(
        db.execute("SELECT * FROM xhs_outcomes_v1 WHERE id=?", (lock_id,)).fetchone()
    )


def _all(db):
    return [
        _unpack(row)
        for row in db.execute("SELECT * FROM xhs_outcomes_v1 ORDER BY rowid DESC")
    ]


@router.get("/dashboard")
def dashboard(response: Response):
    response.headers.update(NO_STORE)
    with storage.connect() as db:
        _init(db)
        items = _all(db)
    return {"items": items, "groups": list(_groups(items))}


@router.post("/lock")
def lock(data: Plan, response: Response):
    response.headers.update(NO_STORE)
    plan = data.snapshot()
    with storage.connect() as db:
        _init(db)
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        if data.parent_id:
            parent = _read(db, data.parent_id)
            _require(
                parent["outcome"] and parent["outcome"]["record"]["complete"],
                "原记录尚未结算，不能作为复测来源。",
            )
            _require(
                parent["plan"]["account"] == data.account
                and parent["plan"]["goal"] == data.goal,
                "复测须与原记录同一账号、同一目标。",
            )
        # Snapshot only previously completed comparable trials. Do not learn from
        # a future import, including one whose publication date is earlier.
        history = []
        for old in _all(db):
            if old["plan"] == plan and not old["outcome"]:
                return old
            if (
                _scope(old["plan"]) == _scope(plan)
                and old["outcome"]
                and old["outcome"]["record"]["complete"]
                and old["outcome"]["recorded_at"] < now
            ):
                history.append(old)
        prior = next(_groups(history), None)
        item = {"id": uuid4().hex, "plan": plan, "locked_at": now, "prior": prior}
        db.execute(
            "INSERT INTO xhs_outcomes_v1 VALUES (?,?,NULL,?,?,'[]')",
            (
                item["id"],
                normalize(data.account),
                json.dumps(item, ensure_ascii=False),
                _digest(item),
            ),
        )
        return _read(db, item["id"])


def _only_fill(old, new):
    _require(not old["complete"], "记录已结算，不能覆盖。请创建复测。", 409)
    for key in (
        "source",
        "post_id",
        "published_at",
        "window_end",
        "b_post_id",
        "b_published_at",
        "b_window_end",
    ):
        _require(old[key] == new[key], "补录必须与原数据同作品、同来源、同窗口。", 409)
    for arm in ("a", "b"):
        for key, value in (old[arm] or {}).items():
            _require(
                value is None or new[arm][key] == value,
                "补录只允许填写原先缺失的计数，不能改写或清空已填数据。",
                409,
            )


def _windows(record):
    for prefix in ("", "b_"):
        if record.get(prefix + "post_id"):
            yield (
                normalize(record[prefix + "post_id"]),
                record[prefix + "published_at"],
                record[prefix + "window_end"],
            )


def _check_unique(db, account, plan, data):
    # A natural post may be edited and read again in a non-overlapping window.
    # Neither A nor B may be counted as a separate prospective trial later.
    windows = list(_windows(data.model_dump()))
    for row in db.execute(
        "SELECT * FROM xhs_outcomes_v1 WHERE account=? AND post_id IS NOT NULL AND id<>?",
        (account, data.id),
    ):
        prev = _unpack(row)
        other = prev["plan"]
        observing = plan["mode"] == other["mode"] == "observation"
        if observing and any(
            plan[k] != other[k] for k in ("goal", "entry", "window_days")
        ):
            continue
        for post, start, end in _windows(prev["outcome"]["record"]):
            for new_post, new_start, new_end in windows:
                if post == new_post:
                    _require(
                        observing and (start >= new_end or end <= new_start),
                        "这个账号的作品已有同窗口记录，不能重复计入或改作随机试验。",
                        409,
                    )


def _save(data, frozen=None, raw_hash=None):
    with storage.connect() as db:
        _init(db)
        db.execute("BEGIN IMMEDIATE")
        item = _read(db, data.id)
        if frozen is not None:
            _require(
                frozen == _fixed(item), "模板与锁定计划不匹配，请重新下载该记录的模板。"
            )
        if (
            frozen
            and data.b is None
            and item["plan"]["b"] is not None
            and not data.complete
        ):
            data = data.model_copy(update={"b": Counts()})
        now = int(time.time())
        data.validate_window(item, now)
        old = item["outcome"]
        if old:
            if old["record"] == data.model_dump():
                return item
            _only_fill(old["record"], data.model_dump())
        plan = item["plan"]
        account = normalize(plan["account"])
        post = normalize(data.post_id)
        _check_unique(db, account, plan, data)
        events = json.loads(
            db.execute(
                "SELECT history FROM xhs_outcomes_v1 WHERE id=?", (data.id,)
            ).fetchone()[0]
        )
        outcome = {**_measure(plan, data), "recorded_at": now, "csv_sha256": raw_hash}
        previous = events[-1]["digest"] if events else item["digest"]
        events.append({"outcome": outcome, "digest": _digest([previous, outcome])})
        db.execute(
            "UPDATE xhs_outcomes_v1 SET post_id=?,history=? WHERE id=?",
            (post, json.dumps(events, ensure_ascii=False), data.id),
        )
        return _read(db, data.id)


@router.post("/record")
def record(data: Record, response: Response):
    response.headers.update(NO_STORE)
    return _save(data)


@router.get("/history/{lock_id}")
def history(lock_id: ID, response: Response):
    response.headers.update(NO_STORE)
    with storage.connect() as db:
        _init(db)
        db.execute("BEGIN")
        _read(db, lock_id)
        events = db.execute(
            "SELECT history FROM xhs_outcomes_v1 WHERE id=?", (lock_id,)
        ).fetchone()[0]
        return {"id": lock_id, "events": json.loads(events)}


LOCKED = (
    "schema",
    "id",
    "digest",
    "mode",
    "goal",
    "entry",
    "unit",
    "denominator",
    "window_days",
)
HEADER = [
    *LOCKED,
    "post_id",
    "source",
    "published_at",
    "window_end",
    "b_post_id",
    "b_published_at",
    "b_window_end",
    "a_base",
    "a_actions",
    "a_guard",
    "b_base",
    "b_actions",
    "b_guard",
    "complete",
    "disjoint",
]


def _fixed(item):
    return {k: str(item[k] if k in item else item["plan"][k]) for k in LOCKED}


@router.get("/template/{lock_id}")
def template(lock_id: ID):
    with storage.connect() as db:
        _init(db)
        item = _read(db, lock_id)
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=HEADER)
    writer.writeheader()
    writer.writerow(_fixed(item))
    return PlainTextResponse(
        "\ufeff" + buf.getvalue(),
        media_type="text/csv",
        headers={
            **NO_STORE,
            "Content-Disposition": f'attachment; filename="xhs-outcomes-{lock_id}.csv"',
        },
    )


def _parse_csv(raw, lock_id):
    try:
        reader = csv.reader(StringIO(raw.decode("utf-8-sig")), strict=True)
        _require(
            next(reader, []) == HEADER, "请使用图文复盘 CSV 模板，保留原始表头和列序。"
        )
        rows = [row for row in reader if row]
    except (UnicodeDecodeError, csv.Error) as exc:
        raise HTTPException(422, "请使用有效的 UTF-8 CSV 文件。") from exc
    _require(
        len(rows) == 1 and len(rows[0]) == len(HEADER),
        "请只填写所选记录的一行数据，保持模板列数不变。",
    )
    fields = dict(zip(HEADER, (s.strip() for s in rows[0]), strict=True))
    _require(fields["id"] == lock_id, "上传的文件属于其他记录。")

    def num(name):
        value = fields[name]
        if not value:
            return None
        _require(
            value.isascii() and value.isdecimal() and len(value) <= 13,
            f"{name} 必须为非负整数或留空。",
        )
        return int(value)

    def flag(name):
        value = fields[name].lower()
        _require(
            value in {"1", "0", "true", "false"}, f"{name} 需要 1、0、true 或 false。"
        )
        return value in {"1", "true"}

    def arm(prefix):
        return {k: num(prefix + "_" + k) for k in ("base", "actions", "guard")}

    b = arm("b")
    try:
        record = Record(
            id=fields["id"],
            post_id=fields["post_id"],
            source=fields["source"],
            published_at=num("published_at"),
            window_end=num("window_end"),
            b_post_id=fields["b_post_id"] or None,
            b_published_at=num("b_published_at"),
            b_window_end=num("b_window_end"),
            a=arm("a"),
            b=b if any(v is not None for v in b.values()) else None,
            complete=flag("complete"),
            disjoint=flag("disjoint"),
        )
    except ValidationError as exc:
        raise HTTPException(422, "请核对作品编号、来源、时间戳和计数范围。") from exc
    return record, {k: fields[k] for k in LOCKED}


@router.post("/import")
def import_csv(file: UploadFile, id: Annotated[str, Form()], response: Response):
    response.headers.update(NO_STORE)
    raw = file.file.read(65537)
    _require(len(raw) <= 65536, "单条回填模板不能超过 64 KiB。", 413)
    data, frozen = _parse_csv(raw, id)
    return _save(data, frozen, hashlib.sha256(raw).hexdigest())

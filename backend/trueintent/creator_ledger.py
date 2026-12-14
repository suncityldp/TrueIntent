"""Prospective creator experiments. A receipt seals the prediction before exposure."""

import csv
import hashlib
import json
import time
from io import StringIO
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, ValidationError, model_validator

from . import creator, storage
from .preflight import normalize

router = APIRouter(prefix="/creator/ledger")
Label = Annotated[str, Field(min_length=1, max_length=120)]
SCOPE = ("platform", "account", "format", "audience", "factor", "metric", "method")
COUNTS = tuple(creator.Variant.model_fields)
HEADER = [
    "lock_id",
    "post_id",
    "published_at",
    "window_end",
    *(f"{arm}_{k}" for arm in ("a", "b") for k in COUNTS),
]


class Comparator(BaseModel, extra="forbid", str_strip_whitespace=True):
    method: Label
    pick: Literal["A", "B"] | None


class Plan(BaseModel, extra="forbid", str_strip_whitespace=True):
    platform: Label
    account: Label
    format: Label
    audience: Label
    trial_id: Label
    factor: Literal["title", "cover", "opening"]
    metric: creator.Metric
    method: Label
    a: str = Field(min_length=1, max_length=500)
    b: str = Field(min_length=1, max_length=500)
    pick: Literal["A", "B"] | None
    comparator: Comparator | None = None
    randomized_single_change: bool = Field(strict=True)

    @model_validator(mode="after")
    def design(self):
        if self.comparator and self.method == self.comparator.method:
            raise ValueError("同场对照应使用不同的预测方法")
        if not self.randomized_single_change:
            raise ValueError("需确认等量随机分流且只改变一个因素")
        if normalize(self.a) == normalize(self.b):
            raise ValueError("A、B 两版需有可区分的内容或素材编号")
        return self


def digest(plan):
    return hashlib.sha256(
        json.dumps(
            plan, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def records(db, receipt=None):
    query = "SELECT lock_id,plan,outcome FROM creator_trials"
    rows = (
        db.execute(query + " ORDER BY rowid DESC")
        if receipt is None
        else db.execute(query + " WHERE lock_id=?", (receipt,))
    )
    for lock_id, raw, outcome in rows:
        plan = json.loads(raw)
        if digest(plan) != lock_id:
            raise HTTPException(409, "锁定内容校验失败，请检查本地数据库")
        yield {
            "lock_id": lock_id,
            **plan,
            "outcome": json.loads(outcome) if outcome else None,
        }


def summaries(items):
    groups = {}
    for row in items:
        key = tuple(row[k] for k in SCOPE)
        g = groups.setdefault(
            key,
            {
                **dict(zip(SCOPE, key, strict=True)),
                "hits": 0,
                "misses": 0,
                "pending": 0,
                "invalid": 0,
                "uncertain": 0,
                "abstain": 0,
                "brier": 0.0,
                "advantage": 0.0,
                "paired": {},
            },
        )
        outcome = row["outcome"]
        if outcome is None:
            g["pending"] += 1
            continue
        status = outcome["status"]
        g[status] += 1
        if status in ("hits", "misses"):
            g["brier"] += (row["prior"]["probability"] - int(status == "hits")) ** 2
        if status in ("hits", "misses", "uncertain"):
            baseline = row.get("comparator")
            if baseline and baseline["pick"]:
                pair = g["paired"].setdefault(
                    baseline["method"], {"n": 0, "different": 0, "gain": 0.0}
                )
                pair["n"] += 1
                pair["different"] += int(row["pick"] != baseline["pick"])
                rates = outcome["primary"]
                pair["gain"] += (
                    rates[row["pick"].lower()] - rates[baseline["pick"].lower()]
                )
            g["advantage"] += outcome["primary"]["delta"] * (
                1 if row["pick"] == "B" else -1
            )
    for g in groups.values():
        for pair in g["paired"].values():
            pair["gain"] /= pair["n"]
        n = g["hits"] + g["misses"]
        total = n + g["uncertain"]
        g["probability"] = (g["hits"] + 1) / (n + 2)
        g["brier"] = g["brier"] / n if n else None
        g["advantage"] = g["advantage"] / total if total else None
    return groups


@router.get("")
def dashboard():
    with storage.connect() as db:
        items = list(records(db))
    return {"items": items, "groups": list(summaries(items).values())}


@router.post("")
def lock(request: Plan):
    fields = request.model_dump()
    with storage.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute(
            "SELECT lock_id,plan FROM creator_trials WHERE platform=? AND account=? AND trial_id=?",
            (request.platform, request.account, request.trial_id),
        ).fetchone()
        if old:
            old_plan = json.loads(old[1])
            if digest(old_plan) == old[0] and all(
                old_plan.get(k) == v for k, v in fields.items()
            ):
                return {"lock_id": old[0], **old_plan}
            raise HTTPException(409, "该实验编号已锁定，不可改写预测")
        scope = tuple(fields[k] for k in SCOPE)
        group = summaries(records(db)).get(
            scope, {"hits": 0, "misses": 0, "probability": 0.5}
        )
        plan = {
            **fields,
            "locked_at": int(time.time()),
            "prior": {k: group[k] for k in ("hits", "misses", "probability")},
        }
        lock_id = digest(plan)
        db.execute(
            "INSERT INTO creator_trials(lock_id,platform,account,trial_id,plan) VALUES (?,?,?,?,?)",
            (
                lock_id,
                request.platform,
                request.account,
                request.trial_id,
                json.dumps(plan, ensure_ascii=False),
            ),
        )
        return {"lock_id": lock_id, **plan}


@router.get("/template", response_class=PlainTextResponse)
def template(lock_id: str):
    with storage.connect() as db:
        if not db.execute(
            "SELECT 1 FROM creator_trials WHERE lock_id=?", (lock_id,)
        ).fetchone():
            raise HTTPException(404, "未找到预测")
    buf = StringIO()
    csv.writer(buf).writerows([HEADER, [lock_id] + [""] * (len(HEADER) - 1)])
    return PlainTextResponse(
        buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=outcome-"
            + lock_id[:10]
            + ".csv"
        },
    )


def measure(trial, pick):
    result = creator.evaluate(trial)
    # For a declared 1:1 split, reject sample-ratio mismatch at about p < .001.
    a, b = trial.a.impressions, trial.b.impressions
    if (a - b) ** 2 > 3.291**2 * (a + b):
        status = "invalid"
    elif pick is None:
        status = "abstain"
    elif result["pick"] is None:
        status = "uncertain"
    else:
        status = "hits" if result["pick"] == pick else "misses"
    return {
        "status": status,
        "primary": result["metrics"][trial.metric],
        "winner": result["pick"] if status != "invalid" else None,
        "opposite": result["opposite"],
    }


def settle(db, row, now):
    lock_id = row[0].strip()
    found = db.execute(
        "SELECT plan,outcome FROM creator_trials WHERE lock_id=?", (lock_id,)
    ).fetchone()
    if not found:
        raise ValueError("找不到对应锁定编号")
    plan = json.loads(found[0])
    if digest(plan) != lock_id:
        raise ValueError("锁定内容校验失败")
    post_id = row[1].strip()
    if not post_id or len(post_id) > 120:
        raise ValueError("请填写平台作品编号")
    if db.execute(
        "SELECT 1 FROM creator_trials WHERE platform=? AND account=? AND post_id=? AND lock_id<>?",
        (plan["platform"], plan["account"], post_id, lock_id),
    ).fetchone():
        raise ValueError("同一作品已有结算，不能重复计入")
    values = [v.strip() for v in row[2:]]
    if not all((not v or v.isdecimal()) and len(v) <= 13 for v in values) or not all(
        values[:2]
    ):
        raise ValueError("请填写 Unix 秒和非负整数人数")
    start, end, *counts = [int(v) if v else None for v in values]
    if start <= plan["locked_at"]:
        raise ValueError("发布时间必须晚于锁定时间")
    if end != start + 7 * creator.DAY or end > now:
        raise ValueError("仅接受已满 7 天的固定观察窗口")
    trial = creator.Trial(
        metric=plan["metric"],
        a=dict(zip(COUNTS, counts[: len(COUNTS)], strict=True)),
        b=dict(zip(COUNTS, counts[len(COUNTS) :], strict=True)),
    )
    payload = {
        "post_id": post_id,
        "published_at": start,
        "window_end": end,
        "trial": trial.model_dump(),
    }
    if found[1]:
        saved = json.loads(found[1])
        if any(saved[k] != v for k, v in payload.items()):
            raise ValueError("已结算，不能覆盖原始结果")
        return False
    outcome = {**payload, **measure(trial, plan["pick"]), "settled_at": now}
    db.execute(
        "UPDATE creator_trials SET outcome=?,post_id=? WHERE lock_id=?",
        (json.dumps(outcome), post_id, lock_id),
    )
    return True


@router.post("/import")
def import_results(file: UploadFile):
    raw = file.file.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise HTTPException(422, "CSV 最大 4 MiB")
    added = unchanged = 0
    try:
        reader = csv.reader(StringIO(raw.decode("utf-8-sig")), strict=True)
        if next(reader, []) != HEADER:
            raise ValueError("请使用回填模板，保留列顺序")
        with storage.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            for row in reader:
                if not row:
                    continue
                if len(row) != len(HEADER):
                    raise ValueError("列数不匹配")
                if settle(db, row, now):
                    added += 1
                else:
                    unchanged += 1
            if not added + unchanged:
                raise ValueError("缺少实验结果")
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "请使用 UTF-8 CSV") from exc
    except (ValueError, csv.Error) as exc:
        detail = (
            exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        )
        raise HTTPException(
            422, f"第 {reader.line_num} 行：{detail}，本批未写入"
        ) from exc
    return {"added": added, "unchanged": unchanged}


@router.get("/failures")
def failures():
    with storage.connect() as db:
        return [
            {
                "trial": r["outcome"]["trial"],
                "pick": r["pick"],
                "expected": {
                    k: r["outcome"][k]
                    for k in ("status", "winner", "primary", "opposite")
                },
            }
            for r in records(db)
            if r["outcome"] and r["outcome"]["status"] == "misses"
        ]


if __name__ == "__main__":
    import sys
    from pathlib import Path

    cases = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    if not cases:
        raise SystemExit("无失败案例")
    for i, case in enumerate(cases, 1):
        if (
            measure(creator.Trial.model_validate(case["trial"]), case["pick"])
            != case["expected"]
        ):
            raise SystemExit(f"案例 {i} 的判定发生变化")
    print(f"{len(cases)} 个失败案例复算一致")

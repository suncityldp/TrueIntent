"""Fixed-horizon creator analytics. All timestamps are UTC Unix seconds."""

import argparse
import csv
import json
import math
from bisect import insort
from collections import defaultdict
from io import StringIO
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from .business_reconcile import observed_difference_interval_95

DAY = 86400
HEADER = (
    "platform,account,format,post_id,title,published_at,views_24h,views_7d,views_30d"
)
Count = Annotated[int, Field(strict=True, ge=0, le=10**12)]


class Variant(BaseModel, extra="forbid"):
    impressions: Annotated[Count, Field(gt=0)]
    clicks: Count
    held_5s: Count | None = None
    midpoint: Count | None = None
    completed: Count | None = None
    follows: Count | None = None

    @model_validator(mode="after")
    def funnel(self):
        if self.clicks > self.impressions or any(
            v is not None and v > self.clicks
            for v in (self.held_5s, self.midpoint, self.completed, self.follows)
        ):
            raise ValueError("点击不能超过曝光，后续人数不能超过点击")
        if (
            self.held_5s is not None
            and self.completed is not None
            and self.completed > self.held_5s
        ):
            raise ValueError("完播人数不能超过 5 秒留存人数")
        if self.midpoint is not None and (
            (self.held_5s is not None and self.midpoint > self.held_5s)
            or (self.completed is not None and self.completed > self.midpoint)
        ):
            raise ValueError("中段留存须介于 5 秒留存与完播之间")
        return self


Metric = Literal["clicks", "held_5s", "midpoint", "completed", "follows"]


class Trial(BaseModel, extra="forbid"):
    a: Variant
    b: Variant
    metric: Metric


def compare(a, n, b, m):
    lo, hi = observed_difference_interval_95(b, m, a, n)
    return {
        "a": a / n,
        "b": b / m,
        "delta": b / m - a / n,
        "interval": [lo / 100, hi / 100],
        "pick": "B" if lo > 0 else "A" if hi < 0 else None,
    }


def evaluate(trial: Trial):
    a, b = trial.a, trial.b
    rows = {}
    for key in ("clicks", "held_5s", "midpoint", "completed", "follows"):
        x, y = getattr(a, key), getattr(b, key)
        if (x is None) != (y is None):
            raise ValueError("同一指标须同时提供 A、B 两版人数")
        if x is not None:
            rows[key] = compare(x, a.impressions, y, b.impressions)
    if trial.metric not in rows:
        raise ValueError("请提供主指标的两版人数")
    diagnostics = []
    for key in ("held_5s", "midpoint", "completed", "follows"):
        if key in rows and rows["clicks"]["delta"] * rows[key]["delta"] < 0:
            diagnostics.append(key)
    return {
        "metrics": rows,
        "pick": rows[trial.metric]["pick"],
        "opposite": diagnostics,
    }


class Tail:
    """Keep a sorted growth sample for rolling forecasts without refitting each time."""

    def __init__(self):
        self.ratios = []
        self.exposure = self.extra = 0

    def add(self, exposure, extra):
        insort(self.ratios, extra / exposure)
        self.exposure += exposure
        self.extra += extra

    def predict(self, exposure):
        ratios = self.ratios
        n = len(ratios)
        rank = (n + 1) // 20
        if not rank:
            return None
        middle = (ratios[(n - 1) // 2] + ratios[n // 2]) / 2
        return {
            "pooled": exposure * self.extra / self.exposure,
            "typical": exposure * middle,
            "bounds": [exposure * ratios[rank - 1], exposure * ratios[-rank]],
        }


def analyze(text, days, target):
    if days not in (7, 30) or target <= 0:
        raise ValueError("请选择 7 或 30 天，目标播放量须为正数")
    reader = csv.reader(StringIO(text.lstrip("\ufeff")), strict=True)
    if next(reader, []) != HEADER.split(","):
        raise ValueError("CSV 表头不匹配，请按模板填写")
    groups = defaultdict(list)
    seen = set()
    for row in reader:
        if not row:
            continue
        if len(row) != 9 or not all(v.strip() for v in row[:5]):
            raise ValueError(f"第 {reader.line_num} 行字段不完整")
        platform, account, kind, post, title, *nums = [v.strip() for v in row]
        if not all(s.isdecimal() and len(s) <= 13 for s in nums[:2]) or any(
            s and (not s.isdecimal() or len(s) > 13) for s in nums[2:]
        ):
            raise ValueError(f"第 {reader.line_num} 行时间或播放量应为非负整数")
        ts, early, week, month = [int(s) if s else None for s in nums]
        if not 10**8 <= ts < 10**10:
            raise ValueError("发布时间请使用 Unix 秒")
        if (week is not None and week < early) or (
            month is not None and month < (week if week is not None else early)
        ):
            raise ValueError(f"第 {reader.line_num} 行累计播放量下降")
        key = (platform, account, post)
        if key in seen:
            raise ValueError("同一账号的作品 ID 重复")
        seen.add(key)
        groups[platform, account, kind].append(
            (ts, post, title, early, week if days == 7 else month)
        )
    if not groups or len(seen) > 5000:
        raise ValueError("请提供 1 至 5000 条作品记录")
    output = []
    for (platform, account, kind), items in sorted(groups.items()):
        items.sort()
        history = Tail()
        pending = []
        scores = []
        cursor = 0
        for ts, post, title, early, final in items:
            # A record enters only after its whole window closed before publication.
            while items[cursor][0] + days * DAY <= ts:
                _, _, _, start, end = items[cursor]
                if end is not None:
                    history.add(start + 1, end - start)
                cursor += 1
            estimate = history.predict(early + 1)
            bounds = estimate and estimate["bounds"]
            if bounds:
                lo, hi = math.floor(early + bounds[0]), math.ceil(early + bounds[1])
                pick = True if lo >= target else False if hi < target else None
                typical = early + estimate["typical"]
                pooled = early + estimate["pooled"]
                if final is not None:
                    scores.append(
                        (
                            abs(final - early),
                            abs(final - typical),
                            pooled - final,
                            lo <= final <= hi,
                            None if early >= target else pick,
                            final >= target,
                            early >= target,
                        )
                    )
                    continue
            if final is None:
                pending.append(
                    {
                        "post": post,
                        "title": title,
                        "early": early,
                        "history": len(history.ratios),
                        "typical": round(typical) if bounds else None,
                        "pooled": round(pooled) if bounds else None,
                        "bounds": [lo, hi] if bounds else None,
                        "reached": early >= target,
                        "pick": pick if bounds and early < target else None,
                    }
                )
        n = len(scores)
        decided = [s for s in scores if s[4] is not None]
        output.append(
            {
                "platform": platform,
                "account": account,
                "format": kind,
                "pending": pending,
                "backtest": {
                    "n": n,
                    "baseline_mae": sum(s[0] for s in scores) / n,
                    "typical_mae": sum(s[1] for s in scores) / n,
                    "total_error": abs(sum(s[2] for s in scores)),
                    "baseline_total_error": sum(s[0] for s in scores),
                    "covered": sum(s[3] for s in scores),
                    "reached": sum(s[6] for s in scores),
                    "decided": len(decided),
                    "correct": sum(s[4] == s[5] for s in decided),
                }
                if n
                else None,
            }
        )
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--days", type=int, choices=(7, 30), required=True)
    parser.add_argument("--target", type=int, required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            analyze(args.csv.read_text(encoding="utf-8-sig"), args.days, args.target),
            ensure_ascii=False,
            indent=2,
        )
    )

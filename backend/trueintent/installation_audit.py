"""Offline, assignment-level installation follow-up at one fixed observation horizon."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from .models import GroundTruthLedger, VisibleStimulus
from .promo_compliance import scan_promo_rules


class Eligible(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    unit_id: str = Field(min_length=1)
    assigned_on: date


class Assignment(Eligible):
    material_version: str = Field(min_length=1)


class SplitPlan(BaseModel):
    """Immutable, user-level 50/50 split for a single campaign."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)
    experiment_id: str = Field(min_length=1)
    seed: str = Field(min_length=1)
    control: str = Field(min_length=1)
    treatment: str = Field(min_length=1)

    def version(self, unit_id: str) -> str:
        key = json.dumps(
            [self.experiment_id, self.seed, unit_id.strip()], ensure_ascii=False
        )
        return (self.control, self.treatment)[
            hashlib.sha256(key.encode()).digest()[0] % 2
        ]


class Roster(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: SplitPlan
    eligible: list[Eligible] = Field(min_length=1)

    def allocate(self):
        if self.plan.control == self.plan.treatment:
            raise ValueError("two different versions required")
        if len({u.unit_id for u in self.eligible}) != len(self.eligible):
            raise ValueError("duplicate eligible unit")
        return [
            Assignment(**u.model_dump(), material_version=self.plan.version(u.unit_id))
            for u in self.eligible
        ]


class Outcome(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    unit_id: str = Field(min_length=1)
    through: date
    extra_charge_fen: StrictInt | None = Field(default=None, ge=0)
    refunded: StrictBool | None = None
    cancelled: StrictBool | None = None
    misunderstanding_complaint: StrictBool | None = None
    net_contribution_fen: StrictInt | None = None


class Audit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: SplitPlan | None = None
    as_of: date
    horizon_days: int = Field(gt=0, strict=True)
    ground_truth_ledger: GroundTruthLedger
    materials: dict[str, VisibleStimulus]
    assignments: list[Assignment] = Field(min_length=1)
    outcomes: list[Outcome]


def summarize(data: Audit, *, roster: Roster | None = None) -> dict:
    assignments = {a.unit_id: a for a in data.assignments}
    if len(assignments) != len(data.assignments):
        raise ValueError("duplicate assignment")
    if roster is not None and (
        data.plan != roster.plan
        or assignments != {a.unit_id: a for a in roster.allocate()}
    ):
        raise ValueError("assignment list differs from frozen roster")
    results = {}
    horizon = timedelta(days=data.horizon_days)
    for row in data.outcomes:
        if row.unit_id not in assignments or row.unit_id in results:
            raise ValueError("unassigned or duplicate outcome")
        if (
            row.through != assignments[row.unit_id].assigned_on + horizon
            or row.through > data.as_of
        ):
            raise ValueError("wrong horizon or future outcome")
        results[row.unit_id] = row

    groups = defaultdict(list)
    for a in data.assignments:
        if a.material_version not in data.materials or a.assigned_on > data.as_of:
            raise ValueError("unknown material version or future assignment")
        groups[a.material_version].append(a)

    checks = {}
    if plan := data.plan:
        if plan.control == plan.treatment or set(data.materials) != {
            plan.control,
            plan.treatment,
        }:
            raise ValueError("plan requires exactly two matching versions")
        if any(plan.version(a.unit_id) != a.material_version for a in data.assignments):
            raise ValueError("assignment differs from split plan")
        n = len(assignments)
        delta = abs(2 * len(groups.get(plan.control, [])) - n)
        checks = {
            "experiment_id": plan.experiment_id,
            "roster_verified": roster is not None,
            "empty_arm": delta == n,
            "split_p_normal_approx": math.erfc(delta / math.sqrt(2 * n))
            if n >= 50
            else None,
        }
    report = {}
    for version, group in sorted(groups.items()):
        scan = scan_promo_rules(data.materials[version], data.ground_truth_ledger)
        mature = [a for a in group if a.assigned_on + horizon <= data.as_of]
        n = len(mature)
        rows = [results[a.unit_id] for a in mature if a.unit_id in results]
        summary = {
            "fee_findings": [
                f for f in scan["findings"] if f["code"] == "service_fee_conflict"
            ],
            "assigned": len(group),
            "pending": len(group) - n,
            "mature": n,
            "missing_records": n - len(rows),
        }
        for field in (
            "extra_charge_fen",
            "cancelled",
            "refunded",
            "misunderstanding_complaint",
        ):
            values = [getattr(row, field) for row in rows]
            positive = sum(bool(v) for v in values)
            missing = n - len(rows) + values.count(None)
            summary[field.removesuffix("_fen")] = {
                "positive": positive,
                "unknown": missing,
                "rate_bounds": [positive / n, (positive + missing) / n] if n else None,
            }
        net = [
            r.net_contribution_fen for r in rows if r.net_contribution_fen is not None
        ]
        summary["net_fen_per_1000_assigned"] = (
            sum(net) * 1000 / n if n and len(net) == n else None
        )
        report[version] = summary
    return {
        "as_of": data.as_of.isoformat(),
        "horizon_days": data.horizon_days,
        "versions": report,
        **({"allocation_check": checks} if checks else {}),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--roster", type=Path, help="Compare against the original eligible roster"
    )
    mode.add_argument(
        "--allocate",
        action="store_true",
        help="Generate assignments from an eligible roster",
    )
    args = parser.parse_args()
    raw = args.snapshot.read_bytes()
    if args.allocate:
        roster = Roster.model_validate_json(raw)
        output = {
            "plan": roster.plan.model_dump(),
            "assignments": [a.model_dump(mode="json") for a in roster.allocate()],
        }
    else:
        frozen = (
            Roster.model_validate_json(args.roster.read_bytes())
            if args.roster
            else None
        )
        output = summarize(Audit.model_validate_json(raw), roster=frozen)
    print(json.dumps(output, ensure_ascii=False, indent=2))

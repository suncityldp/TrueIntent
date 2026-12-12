"""Offline, assignment-level installation follow-up at one fixed observation horizon."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from .models import GroundTruthLedger, VisibleStimulus
from .promo_compliance import scan_promo_rules


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    unit_id: str = Field(min_length=1)
    material_version: str = Field(min_length=1)
    assigned_on: date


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
    as_of: date
    horizon_days: int = Field(gt=0, strict=True)
    ground_truth_ledger: GroundTruthLedger
    materials: dict[str, VisibleStimulus]
    assignments: list[Assignment] = Field(min_length=1)
    outcomes: list[Outcome]


def summarize(data: Audit) -> dict:
    assignments = {a.unit_id: a for a in data.assignments}
    if len(assignments) != len(data.assignments):
        raise ValueError("duplicate assignment")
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
        for field in ("extra_charge_fen", "cancelled", "refunded", "misunderstanding_complaint"):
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
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            summarize(Audit.model_validate_json(args.snapshot.read_bytes())),
            ensure_ascii=False,
            indent=2,
        )
    )

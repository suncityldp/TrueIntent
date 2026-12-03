"""Check deidentified assignment records against aggregate outcome counts."""

import csv
import hashlib
from collections import Counter, defaultdict
from datetime import date, datetime
from io import StringIO


SCOPE_FIELDS = ("campaign_id", "experiment_id", "sku_id", "audience_id", "segment_id",
                "variant_id", "assignment_unit")
REQUIRED_FIELDS = set(SCOPE_FIELDS) - {"audience_id", "segment_id"} | {"unit_id", "assigned_at"}
ALLOWED_FIELDS = set(SCOPE_FIELDS) | {"unit_id", "assigned_at"}


def audit_assignment_counts(assignment_data: bytes, outcome_rows: list[dict], outcome_sha256: str) -> dict:
    try:
        source = assignment_data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("分配日志须为 UTF-8 CSV") from exc
    reader = csv.DictReader(StringIO(source, newline=""))
    headers = reader.fieldnames
    if (headers is None or len(headers) != len(set(headers)) or not REQUIRED_FIELDS <= set(headers)
            or not set(headers) <= ALLOWED_FIELDS):
        raise ValueError("分配日志字段须为实验、案例、商品、方案、分配单位、脱敏单位 ID、分配时间及可选人群／分群")
    expected = {}
    for row in outcome_rows:
        if not row["experiment_id"] or row["assigned_users"] is None or row["assignment_unit"] is None:
            raise ValueError("结果行须有实验 ID、分配单位和分配人数才能核验原始日志")
        key = tuple(row.get(field, "") for field in SCOPE_FIELDS)
        if key in expected:
            raise ValueError("同一分配核验口径有多条结果行；须先按单一统计窗口整理")
        expected[key] = row
    if not expected:
        raise ValueError("结果文件没有可核验行")

    counts = Counter()
    timestamps = defaultdict(list)
    seen_units = {}
    issues = []
    source_rows = 0
    for line, record in enumerate(reader, start=2):
        source_rows += 1
        if None in record or any(value is None for value in record.values()):
            raise ValueError(f"分配日志第 {line} 行列数与表头不一致")
        row = {field: value.strip() for field, value in record.items()}
        if any(not row[field] for field in REQUIRED_FIELDS):
            raise ValueError(f"分配日志第 {line} 行必填字段为空")
        try:
            assigned_at = datetime.fromisoformat(row["assigned_at"])
        except ValueError as exc:
            raise ValueError(f"分配日志第 {line} 行时间须为带时区 ISO 时间") from exc
        if assigned_at.utcoffset() is None:
            raise ValueError(f"分配日志第 {line} 行时间须包含时区")
        key = tuple(row.get(field, "") for field in SCOPE_FIELDS)
        if key not in expected:
            issues.append({"line": line, "kind": "unmatched_assignment_scope"})
            continue
        unit_key = (row["campaign_id"], row["experiment_id"], row["sku_id"],
                    row["assignment_unit"], row["unit_id"])
        if unit_key in seen_units:
            issues.append({"line": line, "kind": "duplicate_or_cross_arm_unit",
                           "first_line": seen_units[unit_key]})
            continue
        seen_units[unit_key] = line
        counts[key] += 1
        timestamps[key].append(assigned_at)
        if assigned_at.date() > date.fromisoformat(expected[key]["measurement_start"]):
            issues.append({"line": line, "kind": "assigned_after_measurement_start_date"})
    if source_rows == 0:
        raise ValueError("分配日志没有数据行")

    groups = []
    for key, outcome in expected.items():
        count = counts[key]
        expected_count = outcome["assigned_users"]
        if count != expected_count:
            issues.append({"kind": "assignment_count_mismatch", "scope": dict(zip(SCOPE_FIELDS, key)),
                           "logged": count, "reported": expected_count})
        times = timestamps[key]
        groups.append({
            **dict(zip(SCOPE_FIELDS, key)),
            "logged_assigned_users": count,
            "reported_assigned_users": expected_count,
            "count_matches": count == expected_count,
            "first_assigned_at": min(times).isoformat() if times else None,
            "last_assigned_at": max(times).isoformat() if times else None,
            "same_start_date_assignments": sum(
                assigned_at.date() == date.fromisoformat(outcome["measurement_start"]) for assigned_at in times),
        })
    return {
        "status": "inconsistent" if issues else "counts_match_source_unverified",
        "causal_status": "randomization_unverified",
        "assignment_source_sha256": hashlib.sha256(assignment_data).hexdigest(),
        "outcome_source_sha256": outcome_sha256,
        "source_rows": source_rows,
        "matched_unique_units": sum(counts.values()),
        "outcome_groups": len(expected),
        "groups": groups,
        "issues": issues,
        "interpretation": "仅复核脱敏分配日志的唯一单位、汇总人数及日期；同日先后、分配算法、日志完整性和原始支付事件未核验，人数吻合不证明随机实验或因果效果",
    }

"""Validate pre-outcome AI feature files against imported business rows."""

import hashlib
import math
import re
from datetime import date, datetime

from .business_data import prediction_row_id, prediction_inputs_csv
from . import journey_v3 as j3
from .evaluation import _read_csv


METADATA = {"id", "source_sha256", "feature_family", "feature_version", "model_id", "feature_available_at"}
OPTIONAL_METADATA = {"simulation_run_id"}
JOURNEY_COLUMNS = ("first_signed_gap", "verified_share", "max_adjacent_delta", "paired_coverage",
                   "first_condition_step", "price_unknown_rate")

FAMILY_COLUMNS = {
    "journey_v2": JOURNEY_COLUMNS,
    "journey_v3": j3.COLUMNS + tuple(c+"__missing" for c in j3.COLUMNS),
    "llm": ("llm_score",),
    "direct": ("direct_intent_score",),
    "ssr": ("ssr_p1", "ssr_p2", "ssr_p3", "ssr_p4", "ssr_p5"),
    "comprehension": ("price_unknown_rate", "price_optimism_bias", "condition_miss_rate"),
    "appliance_3d": ("value_appeal_score", "action_urgency_score", "fulfillment_confidence_score"),
}


def _journey_numbers(row, line):
    values={}
    for field in j3.COLUMNS:
        raw,flag,reason=(row[field+suffix] for suffix in ("","__missing","__reason"))
        prefix=f"journey_v3 行 {line} 列 {field}"
        if flag not in ("0","1") or (flag=="1")!=(raw=="") or (reason not in j3.REASONS if flag=="1" else reason!=""):
            raise ValueError(prefix+" missing_mismatch 缺失标记与原因不一致")
        values[field+"__missing"]=int(flag)
        if flag=="1":
            values[field]=None
            continue
        try:
            v=float(raw)
        except (TypeError,ValueError) as exc:
            raise ValueError(prefix+" invalid_number") from exc
        if not math.isfinite(v) or (v<0 and field!="first_signed_gap_fen"):
            raise ValueError(prefix+" out_of_range")
        if field.endswith(("_share","_rate")) or field=="paired_coverage":
            if v>1:
                raise ValueError(prefix+" invalid_share")
        if field.endswith(("_count","_step")) and (not v.is_integer() or (field.endswith("_step") and not 1<=v<=12)):
            raise ValueError(prefix+" invalid_count")
        if field=="has_rankable_pair" and v not in (0,1) or field=="pair_ess" and v<1:
            raise ValueError(prefix+" invalid_pair")
        values[field]=v
    def reject(key):
        raise ValueError(f"journey_v3 行 {line} 列 {key} inconsistent_values")
    if (values["first_under_share"] or 0)+(values["first_over_share"] or 0)>1+1e-12:
        reject("first_under_share")
    yes,no=values["verified_share"],values["unverified_share"]
    if (yes is None)!=(no is None) or (yes is not None and abs(yes+no-1)>1e-12):
        reject("verified_share")
    if (values["first_comparable_share"] or 0)>(yes or 0)+1e-12:
        reject("first_comparable_share")
    if values["has_rankable_pair"] is not None and any((values[k] is not None)!=bool(values["has_rankable_pair"]) for k in j3.COLUMNS[9:12]):
        reject("has_rankable_pair")
    if values["unseen_condition_count"] and values["complete_disclosure_step"] is not None:
        reject("complete_disclosure_step")
    return values


def parse_feature_batch(data: bytes, source_sha256: str, business_rows: list[dict], *, canonical_journey=False) -> dict:
    expected = {prediction_row_id(row): row for row in business_rows if row["unique_visitors"] > 0}
    if canonical_journey and _read_csv(data,METADATA,"AI 特征文件")[0]["feature_family"]=="journey_v3":
        source_sha256=hashlib.sha256(prediction_inputs_csv(business_rows)).hexdigest()
    return _parse_feature_batch(data, source_sha256, expected)


def parse_prospective_feature_batch(data: bytes, source_sha256: str, input_rows: list[dict]) -> dict:
    expected = {prediction_row_id(row): row for row in input_rows}
    return _parse_feature_batch(data, source_sha256, expected)


def _parse_feature_batch(data: bytes, source_sha256: str, expected: dict[str, dict]) -> dict:
    rows = _read_csv(data, METADATA, "AI 特征文件")
    if any(row[field] is None for row in rows for field in METADATA):
        raise ValueError("AI 特征文件存在缺失的来源元数据")
    family = rows[0]["feature_family"]
    if family == "content_embedding":
        columns = tuple(column for column in rows[0] if re.fullmatch(r"content_embedding_\d{3,4}", column))
        if not columns:
            raise ValueError("内容向量文件至少需要一个 content_embedding_000 数值列")
    elif family in FAMILY_COLUMNS:
        columns = FAMILY_COLUMNS[family]
    else:
        raise ValueError("feature_family 须为 content_embedding、llm、direct、ssr、comprehension 、appliance_3d、journey_v2 或 journey_v3")
    optional_metadata = set(rows[0]) & OPTIONAL_METADATA
    reason_fields={k+"__reason" for k in j3.COLUMNS} if family=="journey_v3" else set()
    if set(rows[0]) != METADATA | optional_metadata | set(columns) | reason_fields:
        raise ValueError("AI 特征文件只允许所选特征族的数值列与来源元数据列")
    version = rows[0]["feature_version"]
    model_id = rows[0]["model_id"]
    if family=="journey_v3" and (version!=j3.VERSION or not optional_metadata):
        raise ValueError("journey_v3 feature_version 或 simulation_run_id 缺失或错误")
    if not version.strip() or not model_id.strip():
        raise ValueError("feature_version 与 model_id 不能为空")
    simulation_run_ids = sorted({row["simulation_run_id"] for row in rows}) if optional_metadata else []
    if optional_metadata and any(not (row["simulation_run_id"] or "").strip() for row in rows):
        raise ValueError("AI 特征文件的模拟运行 ID 不能为空")
    received = {row["id"] for row in rows}
    if received != set(expected):
        raise ValueError(f"AI 特征与业务预测输入 id 不一致：缺少 {len(set(expected) - received)} 条，多出 {len(received - set(expected))} 条")
    if family=="journey_v2" and len(received)!=len(rows):
        raise ValueError("重复业务行")
    values = {}
    available_times = []
    for line,row in enumerate(rows,2):
        if row["source_sha256"] != source_sha256:
            raise ValueError("AI 特征来源哈希与预测输入来源不一致")
        if row["feature_family"] != family or row["feature_version"] != version or row["model_id"] != model_id:
            raise ValueError("同一 AI 特征文件的特征族、版本和模型 ID 须一致")
        try:
            available = datetime.fromisoformat(row["feature_available_at"])
        except ValueError as exc:
            raise ValueError("feature_available_at 须为带时区的 ISO 时间") from exc
        if available.tzinfo is None or available.utcoffset() is None:
            raise ValueError("feature_available_at 须为带时区的 ISO 时间")
        if available.date() >= date.fromisoformat(str(expected[row["id"]]["measurement_start"])):
            raise ValueError("AI 特征须在统计开始日期之前生成；同日时间无法按现有日期粒度核验")
        available_times.append(available.isoformat())
        if family=="journey_v3":
            if not re.fullmatch("[a-f0-9]{64}",row["simulation_run_id"]) or row["simulation_run_id"]!=expected[row["id"]]["material_version"]:
                raise ValueError(f"行 {line} simulation_run_id snapshot_mismatch 快照与素材版本不匹配")
            values[row["id"]]=_journey_numbers(row,line)
            continue
        numeric = {}
        for column in columns:
            try:
                value = float(row[column])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{column} 须为有限数值") from exc
            if not math.isfinite(value):
                raise ValueError(f"{column} 须为有限数值")
            numeric[column] = value
        if family=="journey_v2":
            if not optional_metadata or not re.fullmatch("[a-f0-9]{64}",row["simulation_run_id"]):
                raise ValueError("需要冻结链路的快照摘要")
            if any(not 0<=numeric[k]<=1 for k in ("verified_share","paired_coverage","price_unknown_rate")):
                raise ValueError("链路覆盖率须在 0 到 1 之间")
        if family == "llm" and not 0 <= numeric["llm_score"] <= 1:
            raise ValueError("llm_score 须在 0 到 1 之间")
        if family == "direct" and not 1 <= numeric["direct_intent_score"] <= 5:
            raise ValueError("direct_intent_score 须在 1 到 5 之间")
        if family == "ssr" and (any(not 0 <= value <= 1 for value in numeric.values()) or abs(sum(numeric.values()) - 1) > 1e-5):
            raise ValueError("SSR 五级分布须为非负概率且合计为 1")
        if family == "comprehension" and any(not 0 <= value <= 1 for value in numeric.values()):
            raise ValueError("理解偏差特征须在 0 到 1 之间")
        if family == "appliance_3d" and any(not 1 <= value <= 5 for value in numeric.values()):
            raise ValueError("家电三维正交特征须在 1 到 5 之间")
        values[row["id"]] = numeric
    return {
        "family": family, "version": version, "model_id": model_id,
        **({"simulation_run_ids": simulation_run_ids} if simulation_run_ids else {}),
        **({"simulation_run_id": simulation_run_ids[0]} if len(simulation_run_ids) == 1 else {}),
        "sha256": hashlib.sha256(data).hexdigest(), "source_sha256": source_sha256,
        "columns": columns, "values": values,
        "earliest_available_at": min(available_times), "latest_available_at": max(available_times),
        "availability_rule": "特征时间须早于业务统计开始的本地日期；正式预测仍需核对原始时区与上线时间",
    }

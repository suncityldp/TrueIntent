"""Export SSR distributions from a saved consumer run for matched future proposals."""

import csv
import hashlib
import json
from decimal import Decimal
from io import StringIO

from .business_data import prediction_row_id
from .business_features import parse_prospective_feature_batch
from .business_predict import parse_inputs
from .models import ExperimentInput
from .runner import input_snapshot_sha256, summarize


FIELDS = ("id", "source_sha256", "feature_family", "feature_version", "model_id",
          "feature_available_at", "simulation_run_id", "ssr_p1", "ssr_p2", "ssr_p3", "ssr_p4", "ssr_p5")


def export_ssr(result: dict, input_data: bytes) -> bytes:
    if result.get("input_snapshot_sha256") != input_snapshot_sha256(result["input"]):
        raise ValueError("模拟实验输入摘要缺失或不一致")
    experiment = ExperimentInput.model_validate(result["input"])
    if result["summary"] != summarize(result["records"], experiment):
        raise ValueError("模拟实验汇总与逐人响应不一致")
    if not result["summary"]["paired_persona_count"]:
        raise ValueError("没有完整配对的消费者响应，不能导出 SSR 特征")
    input_rows = parse_inputs(input_data)
    variants = {variant.id: variant for variant in experiment.variants}
    if (len(input_rows) != len(variants)
            or {row["variant_id"] for row in input_rows} != set(variants)
            or len({row["sku_id"] for row in input_rows}) != 1):
        raise ValueError("一次模拟只可关联同一商品、每方案一行的完整事前预测输入")
    distributions = {row["id"]: row["intent_distribution"] for row in result["summary"]["variants"]}
    provider = experiment.provider
    specification = {
        "chat_base_url": provider.base_url, "chat_model": provider.chat_model,
        "embedding_base_url": provider.embedding_base_url, "embedding_model": provider.embedding_model,
        "embedding_prefix": provider.embedding_prefix, "temperature": provider.temperature,
        "personas": [persona.model_dump(mode="json") for persona in experiment.personas],
        "anchor_version": experiment.anchor_version,
        "prompt_version": result["prompt_version"],
        "ssr_algorithm_version": result["ssr_algorithm_version"],
    }
    version = "simulated-ssr-v1:" + hashlib.sha256(json.dumps(
        specification, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:20]
    source_hash = hashlib.sha256(input_data).hexdigest()
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS)
    writer.writeheader()
    for row in input_rows:
        variant = variants[row["variant_id"]]
        offer = variant.offer or experiment.product
        benefits = "；".join(value for value in (row["promotion_rules"], row["service_benefits"]) if value)
        if (row["product_title"] != experiment.product.title
                or row["product_description"] != experiment.product.description
                or row["marketing_copy"] != variant.marketing_copy
                or Decimal(str(row["final_price"])) != Decimal(str(offer.final_price))
                or benefits != offer.benefits):
            raise ValueError(f"方案 {variant.id} 的商品、文案、到手价或权益与模拟输入不一致")
        writer.writerow({
            "id": prediction_row_id(row), "source_sha256": source_hash,
            "feature_family": "ssr", "feature_version": version,
            "model_id": f"{provider.chat_model}|{provider.embedding_model}",
            "feature_available_at": result["created_at"],
            "simulation_run_id": result["id"],
            **{f"ssr_p{index + 1}": probability for index, probability in enumerate(distributions[variant.id])},
        })
    data = output.getvalue().encode("utf-8")
    parse_prospective_feature_batch(data, source_hash, input_rows)
    return data


COMPREHENSION_FIELDS = (
    "id", "source_sha256", "feature_family", "feature_version", "model_id",
    "feature_available_at", "simulation_run_id",
    "price_unknown_rate", "price_optimism_bias", "condition_miss_rate",
)


def export_comprehension(result: dict, input_data: bytes) -> bytes:
    """Export Stage 2 comprehension audit features for matched future proposals."""
    audit = result.get("comprehension_audit")
    if not isinstance(audit, dict) or not audit.get("by_variant"):
        raise ValueError("该模拟实验未包含权益理解偏差审计结果（comprehension_audit）")
    experiment = ExperimentInput.model_validate(result["input"])
    input_rows = parse_inputs(input_data)
    by_variant = audit["by_variant"]
    if {row["variant_id"] for row in input_rows} - set(by_variant):
        raise ValueError("事前预测输入包含未在理解审计结果中出现的方案 ID")
    source_hash = hashlib.sha256(input_data).hexdigest()
    provider = experiment.provider
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=COMPREHENSION_FIELDS)
    writer.writeheader()
    for row in input_rows:
        item = by_variant[row["variant_id"]]
        writer.writerow({
            "id": prediction_row_id(row),
            "source_sha256": source_hash,
            "feature_family": "comprehension",
            "feature_version": "comprehension-audit-v1",
            "model_id": provider.chat_model,
            "feature_available_at": result["created_at"],
            "simulation_run_id": result["id"],
            "price_unknown_rate": float(item["price_unknown_rate"] or 0.0),
            "price_optimism_bias": float(item["price_optimism_bias"] or 0.0),
            "condition_miss_rate": float(item["condition_miss_rate"] or 0.0),
        })
    data = output.getvalue().encode("utf-8")
    parse_prospective_feature_batch(data, source_hash, input_rows)
    return data

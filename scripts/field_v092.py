"""Private field acceptance. Only an anonymous aggregate should leave the field workspace."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from trueintent.quote_v2 import VERSION, QuoteV2, evaluate_quote
from trueintent.scan_v2 import Evidence

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = {"jd", "tmall", "douyin", "pdd"}
CASES = {
    "parallel",
    "sequential",
    "step",
    "policy_cap",
    "ineligible",
    "trade_in",
    "rebate",
    "installation",
}
NEGATIVES = {"no_evidence", "wrong_sku", "expired_policy"}
MISSING = (
    ValueError,
    KeyError,
    TypeError,
    OSError,
    ZoneInfoNotFoundError,
    AttributeError,
    OverflowError,
)


class Incomplete(ValueError):
    pass


def require(value, reason):
    if not value:
        raise Incomplete(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False
    ).encode("utf8")


def private_bytes(folder, name):
    require(
        isinstance(name, str) and name and not Path(name).is_absolute(),
        "须提供相对文件名",
    )
    path = (folder / name).resolve()
    require(path.is_relative_to(folder) and path.is_file(), "缺少文件或文件路径越界")
    data = path.read_bytes()
    require(data, "证据文件为空")
    return data


def ratio(success, n):
    if n == 0:
        return {"value": None, "wilson95": None}
    z = 1.959963984540054
    p = success / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {"value": p, "wilson95": [max(0, center - radius), min(1, center + radius)]}


def geometry(box):
    x, y, w, h = box["rect"]
    require(
        all(
            type(n) in (float, int) and math.isfinite(n) and n >= 0
            for n in (x, y, w, h)
        )
        and w * h > 0,
        "位置无效",
    )
    return x, y, w, h


def overlap(a, b):
    if any(a[k] != b[k] for k in ("sku_id", "condition_id", "frame_id")):
        return 0
    x, y, w, h = geometry(a)
    i, j, u, v = geometry(b)
    area = max(0, min(x + w, i + u) - max(x, i)) * max(0, min(y + h, j + v) - max(y, j))
    return area / (w * h + u * v - area)


def detect(box):
    from trueintent.ocr_local import salience

    geometry(box)
    benefit, condition = box["benefit"], box["condition"]
    values = [
        benefit["height_px"],
        condition["height_px"],
        benefit["contrast"],
        condition["contrast"],
    ]
    require(
        all(
            v is None or type(v) in (int, float) and math.isfinite(v) and v > 0
            for v in values
        ),
        "视觉数据不合法",
    )
    measured = salience(*values) if None not in values else None
    top, height = condition["top"], condition["viewport_height"]
    require(
        top is None or type(top) in (int, float) and math.isfinite(top), "纵坐标不合法"
    )
    require(
        height is None
        or type(height) in (int, float)
        and math.isfinite(height)
        and height > 0,
        "视口无效",
    )
    return {k: box[k] for k in ("sku_id", "condition_id", "frame_id", "rect")} | {
        "salience": measured,
        "buried": None if measured is None else measured < 0.12,
        "outside": top >= height if top is not None and height is not None else None,
    }


def adjudicate(label):
    geometry(label)
    require(
        all(
            label[k]
            for k in (
                "sku_id",
                "condition_id",
                "frame_id",
                "independent_id",
                "benefit_text",
                "condition_text",
            )
        ),
        "视觉标注不全",
    )
    a, b = label["reviews"]
    require(
        a["id"] and b["id"] and a["id"] != b["id"] and label["independent"] is True,
        "须两位不同复核人独立标注",
    )
    require(
        all(
            type(r["buried"]) is bool and r["viewport"] and r["location"]
            for r in (a, b)
        ),
        "须复核位置和视口",
    )
    chosen = a
    if any(a[k] != b[k] for k in ("buried", "location", "viewport")):
        chosen = label["adjudication"]
        require(
            chosen["id"]
            and chosen["id"] not in (a["id"], b["id"])
            and type(chosen["buried"]) is bool
            and chosen["viewport"]
            and chosen["location"],
            "分歧须由第三人裁决",
        )
    return chosen["buried"]


def compare(predictions, labels):
    # Each prediction and each annotation is consumed at most once.
    dedup = []
    for hit in predictions:
        if not any(overlap(hit, other) >= 0.9 for other in dedup):
            dedup.append(hit)
    predictions = dedup
    pairs = sorted(
        (
            (overlap(a, b), i, j)
            for i, a in enumerate(predictions)
            for j, b in enumerate(labels)
        ),
        reverse=True,
    )
    matched, taken = {}, set()
    for score, i, j in pairs:
        if score >= 0.5 and i not in taken and j not in matched:
            matched[j] = i
            taken.add(i)
    result = Counter()
    for j, label in enumerate(labels):
        positive = adjudicate(label)
        flagged = j in matched and predictions[matched[j]]["buried"] is True
        result[
            "TP"
            if positive and flagged
            else "FN"
            if positive
            else "FP"
            if flagged
            else "TN"
        ] += 1
        if j not in matched or predictions[matched[j]]["buried"] is None:
            result["unknown"] += 1
    # Unmatched positives are extra alerts, not independent negative examples.
    result["extra_alerts"] += sum(
        p["buried"] is True and i not in taken for i, p in enumerate(predictions)
    )
    return result


def summary(c):
    tp, fp, fn, tn = (c[k] for k in ("TP", "FP", "FN", "TN"))
    return {k: c[k] for k in ("TP", "FP", "FN", "TN", "unknown", "extra_alerts")} | {
        "recall": ratio(tp, tp + fn),
        "precision": ratio(tp, tp + fp + c["extra_alerts"]),
        "false_positive_rate": ratio(fp, fp + tn),
        "preliminary": tp + fn < 20 or tn + fp < 20,
    }


def exclusions(case):
    tests = case["negative_controls"]
    result = {}
    for name, raw in tests.items():
        control = QuoteV2.model_validate(raw)
        require(name in NEGATIVES and not control.synthetic, "反例类型错误")
        outcome = evaluate_quote(control)
        if name == "no_evidence":
            require(not control.evidence, "无独立凭证反例不符")
        elif name == "wrong_sku":
            require(
                control.scope
                and control.evidence
                and all(
                    e.scope.sku_id != control.scope.sku_id for e in control.evidence
                ),
                "错款反例不符",
            )
        else:
            require(
                any(
                    v in ("outside_policy_year", "outside_window")
                    for v in outcome["excluded"].values()
                ),
                "过期政策反例不符",
            )
        result[name] = outcome["verification_state"]
    return result


def covered(quote, scenario):
    tags = set()
    trace = {r["rule_id"]: r for r in scenario["rule_trace"] if r["matched"]}
    active = [r for r in quote.rules if r.rule_id in trace]
    if (
        sum(
            not r.after
            and not r.requires
            and r.stage == "discount"
            and r.threshold_basis == "promo_base"
            for r in active
        )
        >= 2
    ):
        tags.add("parallel")
    if any(
        r.after or r.requires or r.stage == "policy" and len(active) > 1 for r in active
    ):
        tags.add("sequential")
    if any(r.kind == "step" for r in active):
        tags.add("step")
    if any(r.policy and trace[r.rule_id]["uncapped_fen"] > r.cap_fen for r in active):
        tags.add("policy_cap")
    if any(r.eligibility is False for r in quote.rules):
        tags.add("ineligible")
    for flow in quote.flows:
        if flow.kind in ("asset_credit", "asset_income"):
            tags.add("trade_in")
        if flow.kind in ("rebate", "card", "coupon", "points"):
            tags.add("rebate")
        if flow.kind in ("service_now", "service_later"):
            tags.add("installation")
    return sorted(tags)


def predict(case, folder, freeze, plan):
    for k in (
        "activity",
        "sku_family",
        "creative_family",
        "channel",
        "region",
        "device",
        "adapter_version",
        "authorized_scope",
        "purpose",
        "rules_text",
        "rules_version",
        "public_material",
        "platform",
        "observed_combinations",
    ):
        require(case[k], "材料字段不完整")
    require(
        case["platform"] in PLATFORMS and case["capture"] in ("live", "replay"),
        "平台或采集方式不合法",
    )
    require(
        case["authorized"] is True and case["purpose"] == "field_acceptance",
        "缺少现场验收授权",
    )
    require(
        case["automatic_unedited"] is True and case["automatic_version"],
        "须保留人工修改前的自动结果及版本",
    )
    require(
        all(
            case[k] not in plan["development"][k]
            for k in ("activity", "sku_family", "creative_family")
        ),
        "开发与验收重叠",
    )
    require(
        all(
            case[k] is None or type(case[k]) is bool
            for k in ("member", "coupon", "subsidy")
        ),
        "资格必须为三态",
    )
    observed = datetime.fromisoformat(case["captured_at"])
    require(
        observed.tzinfo
        and observed <= freeze
        and observed.astimezone(ZoneInfo(case["timezone"])).utcoffset()
        == observed.utcoffset(),
        "采集时间或时区不符",
    )
    quote = QuoteV2.model_validate(case["quote"])
    require(
        not quote.evidence and not quote.synthetic and quote.invoice_fen is None,
        "不能将凭证或合成数据传给求值器",
    )
    require(
        quote.source_ref
        and quote.scope
        and quote.scope.complete()
        and quote.observed_at == observed,
        "缺少同条件交易范围",
    )
    require(
        quote.scope.platform == case["platform"]
        and quote.scope.region == case["region"]
        and quote.scope.channel == case["channel"],
        "核价范围不一致",
    )
    require(
        any(
            line.sku_id == quote.scope.sku_id and line.quantity == quote.scope.quantity
            for line in quote.lines
        ),
        "规格或数量不匹配",
    )
    material = private_bytes(folder, case["public_material"])
    require(sha(material) == case["material_sha256"], "公开材料摘要不一致")
    result = evaluate_quote(quote)
    unique = (
        result["status"] == "quoted"
        and len(result["scenarios"]) == 1
        and not any(r.eligibility is None for r in quote.rules)
    )
    return {
        "case_id": case["case_id"],
        "analysis_id": result["analysis_id"],
        "input_digest": sha(encoded(case)),
        "status": result["status"] if unique else "unknown",
        "pay_now_fen": result["scenarios"][0]["checkout_pay_now_fen"]
        if unique
        else None,
        "boundaries": covered(quote, result["scenarios"][0]) if unique else [],
        "automatic": [detect(box) for box in case["automatic"]],
        "negative_controls": exclusions(case),
    }


def assess(plan, inputs, gold, out):
    ids = plan["locked_cases"]
    require(
        plan["version"] == 1
        and len(ids) == len(set(ids)) == 20
        and all(re.fullmatch(r"[A-Za-z0-9_-]{1,80}", i) for i in ids),
        "须事前锁定 20 个不同匿名编号",
    )
    require(
        plan["algorithm"] == VERSION and plan["threshold"] == 0.12,
        "规则或显著性阈值与预注册不一致",
    )
    freeze = datetime.fromisoformat(plan["frozen_at"])
    require(
        freeze.tzinfo and plan["unused_holdout"] is True,
        "须提供带时区的锁定时间和独立盲验集",
    )
    raw = private_bytes(inputs, "cases.json")
    require(sha(raw) == plan["inputs_sha256"], "锁定输入摘要不符")
    batch = json.loads(raw)
    cases = {c["case_id"]: c for c in batch["cases"]}
    excluded = batch["excluded"]
    require(
        len(cases) == len(batch["cases"]) and set(cases) == set(ids),
        "病例与锁定名单不符",
    )
    require(
        all(r["case_id"] not in cases and r["reason"] for r in excluded),
        "排除清单须列原因",
    )
    predictions, gaps, failed = {}, [], []
    metrics = {
        "collected": len(ids) + len(excluded),
        "selected": len(ids),
        "excluded": len(excluded),
        "parse_failures": 0,
        "unknown": 0,
        "conflicts": 0,
        "verified_cases": 0,
        "hits": 0,
        "false_verifications": 0,
        "review_seconds": 0,
    }
    platforms, replay, boundaries, negatives, scenarios = (
        set(),
        set(),
        set(),
        set(),
        set(),
    )
    for key in ids:
        case = cases[key]
        try:
            pre = predict(case, inputs, freeze, plan)
            predictions[key] = pre
            if pre["pay_now_fen"] is None:
                metrics["unknown"] += 1
            controls = pre["negative_controls"]
            negatives.update(controls)
            metrics["false_verifications"] += sum(
                v == "verified" for v in controls.values()
            )
            scenario = sha(
                encoded(
                    [
                        case["activity"],
                        case["quote"]["scope"],
                        case["member"],
                        case["coupon"],
                        case["subsidy"],
                    ]
                )
            )
            require(scenario not in scenarios, "重复核价情景")
            scenarios.add(scenario)
            boundaries.update(pre["boundaries"])
            if (
                case["capture"] == "live"
                and case["dynamic_change"] is True
                and case["manual_match"] is True
            ):
                platforms.add(case["platform"])
            elif case["capture"] == "replay":
                replay.add(case["platform"])
        except MISSING as exc:
            predictions[key] = {"status": "parse_failed"}
            metrics["parse_failures"] += 1
            gaps.append(str(exc) if isinstance(exc, Incomplete) else "输入解析失败")
    frozen = encoded(
        {"manifest_sha256": sha(encoded(plan)), "predictions": predictions}
    )
    out.mkdir(parents=True, exist_ok=True)
    with (out / "field-predictions.json").open("xb") as target:
        target.write(frozen)
    metrics.update(
        prediction_sha256=sha(frozen),
        live_platforms=sorted(platforms),
        replay_platforms=sorted(replay),
        boundaries=sorted(boundaries),
        negative_controls=sorted(negatives),
    )
    if PLATFORMS - platforms:
        gaps.append("缺少经核对的四端实采或动态变化")
    if CASES - boundaries:
        gaps.append("缺少交易边界覆盖")
    if NEGATIVES - negatives:
        gaps.append("缺少反例")
    if metrics["false_verifications"]:
        failed.append("反例误核")
    if metrics["unknown"]:
        failed.append("锁定样本存在未知报价")
    # The first access to any reference amount occurs after exclusive creation of the snapshot.
    gold_rows = json.loads(private_bytes(gold, "labels.json"))
    require(
        len(gold_rows) == 20 and {r["case_id"] for r in gold_rows} == set(ids),
        "金标与锁定名单不符",
    )
    automatic, corrected, reviewed = Counter(), Counter(), 0
    independent, receipts = set(), set()
    details = []
    for ref in gold_rows:
        key = ref["case_id"]
        case, pre = cases[key], predictions[key]
        if pre["status"] == "parse_failed":
            continue
        quote = QuoteV2.model_validate(case["quote"])
        proof = Evidence.model_validate(ref["receipt"])
        require(
            proof.source_kind in ("verified_receipt", "verified_checkout")
            and proof.price_basis == "pay_now"
            and proof.independent(quote.scope, quote.source_ref, quote.observed_at)
            and proof.observed_at <= freeze
            and proof.amount_fen is not None
            and type(ref["checked_fen"]) is int
            and ref["checked_fen"] == proof.amount_fen,
            "凭证范围、支付口径或独立核对额不符",
        )
        receipt = sha(private_bytes(gold, ref["receipt_file"]))
        require(
            receipt != case["material_sha256"]
            and receipt not in receipts
            and receipt == ref["receipt_sha256"],
            "凭证重复、自证或摘要不符",
        )
        receipts.add(receipt)
        delta = (
            pre["pay_now_fen"] - proof.amount_fen
            if pre["pay_now_fen"] is not None
            else None
        )
        metrics["verified_cases"] += 1
        metrics["hits"] += int(delta == 0)
        metrics["conflicts"] += int(delta not in (0, None))
        details.append({"case_id": key, "error_fen": delta})
        labels = ref["labels"]
        for label in labels:
            require(
                label["independent_id"] not in independent
                and label["sku_id"] == quote.scope.sku_id,
                "视觉样本重复或错款",
            )
            independent.add(label["independent_id"])
        automatic.update(compare(pre["automatic"], labels))
        if ref.get("corrected") is not None:
            corrected.update(compare([detect(b) for b in ref["corrected"]], labels))
            reviewed += 1
        duration = ref["review_seconds"]
        require(
            type(duration) in (int, float)
            and math.isfinite(duration)
            and duration >= 0,
            "复核时间无效",
        )
        metrics["review_seconds"] += duration
    metrics.update(
        automatic=summary(automatic),
        corrected=summary(corrected) if reviewed else None,
        corrected_cases=reviewed,
    )
    recall = metrics["automatic"]["recall"]["value"]
    if metrics["conflicts"]:
        failed.append("预测与凭证不一致")
    if recall is None:
        gaps.append("无独立阳性")
    elif recall < 0.9:
        failed.append("独立阳性召回未达 90%")
    if metrics["automatic"]["preliminary"]:
        gaps.append("视觉初测，独立阳性或阴性不足 20")
    if metrics["hits"] != 20:
        gaps.append("未达到 20/20 同范围零分误差")
    with (out / "field-errors.json").open("xb") as target:
        target.write(encoded({"comparisons": details, "excluded": excluded}))
    return {
        "status": "failed" if failed else "blocked" if gaps else "passed",
        "metrics": metrics,
        "gaps": sorted(set(failed + gaps)),
    }


def run(manifest: Path | None, out: Path) -> dict:
    try:
        require(
            manifest and manifest.is_file(),
            "缺少私有现场清单、授权实采、20 份独立凭证或盲验标注",
        )
        base = manifest.resolve().parent
        inputs, gold = (base / "inputs").resolve(), (base / "gold").resolve()
        require(
            all(
                p.is_relative_to(base) and not p.is_relative_to(ROOT)
                for p in (base, inputs, gold)
            )
            and inputs != gold
            and not any(out.resolve().is_relative_to(p) for p in (ROOT, inputs, gold)),
            "清单与报告须在仓库外，输入、金标和报告分区存储",
        )
        plan = json.loads(manifest.read_bytes())
        require(plan["source"] == "authorized_live", "仅接受已授权的独立现场数据")
        return assess(plan, inputs, gold, out)
    except MISSING as exc:
        return {
            "status": "blocked",
            "metrics": {},
            "gaps": [
                str(exc)
                if isinstance(exc, Incomplete)
                else "数据、授权凭证或标注不完整，请检查字段和输出目录"
            ],
        }

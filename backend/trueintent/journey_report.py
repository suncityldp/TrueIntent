"""Frozen, replayable consumer observations. Never serialize provider credentials."""

from copy import deepcopy

from . import storage
from .journey_funnel import (
    PROMPT_VERSION,
    JourneyFunnelRequest,
    aggregate_journey_records,
    digest,
)
from .journey_quote import Scenario


def stamp(ms):
    if ms is None:
        return "时间未知"
    return f"{ms // 60000:02d}:{ms // 1000 % 60:02d}"


def freeze(report, req, quality, parent=None, model=None):
    steps = report["steps"]
    warnings = [
        f"第 {row['step_index']} 屏 · {row['advice']}"
        for row in quality["steps"]
        if row["issues"]
    ]
    if report["unknown_share"]:
        warnings.append("观测不完整，未确定结局单列")
    if not report["overall_abandon_share"]:
        warnings.append("未观察到主动退出")
    if any(s.sku_id is None for s in req.steps):
        warnings.append("SKU 未确认，原始同人差不参与同款排名")
    if any(
        a.timestamp_ms is not None
        and b.timestamp_ms is not None
        and a.timestamp_ms > b.timestamp_ms
        for a, b in zip(req.steps, req.steps[1:])
    ):
        warnings.append("人工调整屏序，与源时间轴不同")
    if req.report_schema_version == 1:
        warnings.append("旧客户端请升级到 v2 查看配对门槛、未确定结局和核价依据")
    evidence = []
    for step, q in zip(steps, quality["steps"]):
        step["input_mode"] = q["input_mode"]
        step["image_hash"] = q["image_hash"]
        step["time_label"] = stamp(step["timestamp_ms"])
        step["evidence_ids"] = []
        text = " ".join([step["visible_price_text"], step["visible_summary"]]).strip()
        regions = [dict(text=text, role="整屏", bbox_norm=None), *step["regions"]]
        for region in regions:
            ref = dict(
                step_id=step["step_id"],
                source_id=step["source_id"],
                timestamp_ms=step["timestamp_ms"],
                **region,
                source=step["text_source"],
                review_state="confirmed" if step["reviewed"] else "pending",
                revision=step["revision"],
                image_hash=q["image_hash"],
            )
            ref["evidence_id"] = digest(ref)[:24]
            evidence.append(ref)
            step["evidence_ids"].append(ref["evidence_id"])
        for fact in step["price_facts"]:
            fact.update(
                sku_id=step["sku_id"],
                source=step["text_source"],
                evidence_id=step["evidence_ids"][0],
            )
    findings = []
    for index in sorted(set(report["first_disclosure"].values())):
        condition = "、".join(
            k for k, v in report["first_disclosure"].items() if v == index
        )
        m = next(s for s in steps if s["step_index"] == index)
        base = steps[0]
        if m is base or not base["price_facts"] or base["input_mode"] == "price_only":
            continue
        pair = m["vs_first"]
        original = base["visible_price_text"] or base["visible_summary"]
        verified = base["mean_signed_gap"] is not None and pair["rankable"]
        fact = (
            f"已采集文字中，第 {index} 屏首次写明「{condition}」。首屏「{original}」。"
        )
        totals = {r["final_price"] for r in base["quotes"].values()}
        if len(totals) == 1 and None not in totals:
            fact += f"本组核算价 {next(iter(totals)):g} {base['currency']}。"
        concern = (
            f"{pair['pair_count']} 个同人配对，累计变化 {pair['delta']:+.2f} {m['currency']}。"
            if pair["rankable"]
            else "配对证据不足，需复核。"
        )
        proposed = "在首屏价格旁并列常规价与资格，写明「" + condition + "」。"
        rule = base["scenario"]
        if rule and rule["rules"] and rule["sku_id"] == base["sku_id"]:
            proposed = (
                f"在首屏价格旁写明「本款标价 {rule['unit_price']} {base['currency']}。"
                + "。".join(r["source_text"] for r in rule["rules"])
                + "」。"
            )
        findings.append(
            dict(
                step_index=index,
                fact=fact,
                concern=concern,
                suggestion=proposed,
                verify="复测首屏绝对误差、资格理解及实际退出。",
                original=original,
                evidence_ids=base["evidence_ids"] + m["evidence_ids"],
                affected=[p for p, r in base["quotes"].items() if (r["gap"] or 0) > 0],
                counterexamples=[
                    p
                    for p, r in base["quotes"].items()
                    if r["gap"] is not None and r["gap"] <= 0
                ],
                priority=0
                if verified and base["image_hash"] and m["image_hash"]
                else 1,
            )
        )
    for m in steps:
        if m["quote_status"] in {
            "settlement_conflict",
            "rule_conflict",
            "expired",
            "scope_mismatch",
        }:
            findings.append(
                dict(
                    step_index=m["step_index"],
                    fact="账本需核验 · " + m["quote_status"],
                    concern="缺确定报价",
                    suggestion="复核本屏结算价、适用范围和优惠次序。",
                    verify="重新核价",
                    priority=0,
                    evidence_ids=m["evidence_ids"],
                    affected=[],
                    counterexamples=[],
                )
            )
    shock = report["max_adjacent_shock_step"]
    if shock:
        pair = shock["vs_previous"]
        findings.append(
            dict(
                step_index=shock["step_index"],
                fact="同款相邻屏有可比报价",
                concern=f"模拟感知均价上调 {pair['delta']:.2f} {shock['currency']}，原因待核对。",
                suggestion="核对前后规格、优惠资格与新增费用，在价格旁说明适用范围。",
                verify="复测同人差与覆盖率",
                priority=2,
                evidence_ids=steps[steps.index(shock) - 1]["evidence_ids"]
                + shock["evidence_ids"],
                affected=[r["persona_id"] for r in pair["pairs"] if r["delta"] > 0],
                counterexamples=[
                    r["persona_id"] for r in pair["pairs"] if r["delta"] <= 0
                ],
            )
        )
    findings.sort(key=lambda x: (x["priority"], -len(x["affected"]), x["step_index"]))
    payload = req.model_dump(mode="json", exclude={"provider"})
    v3 = req.report_schema_version == 3
    allowed = {"region", "has_old_device", "地区", "是否有旧机", "家庭人数"}
    if v3:
        allowed = {
            "region",
            "地区",
            "has_old_device",
            "是否有旧机",
            "member",
            "is_member",
            "会员",
            "是否会员",
            "has_coupon",
            "已领店铺券",
            "已领券",
        }
    for p in payload["personas"]:
        p["attributes"] = {k: v for k, v in p["attributes"].items() if k in allowed}
    if model is None:
        model = dict(
            name=report["chat_model"],
            seed_support="not_sent",
            temperature=req.provider.temperature if req.provider else None,
            prior=req.cautious_prior,
            vision=any(q["attached_image_count"] for q in quality["steps"]),
        )
    events = [event for t in report["persona_trajectories"] for event in t["events"]]
    snapshot = dict(
        request=payload,
        model=model,
        events=events,
        quality=quality,
        metric_version="journey-3.0" if v3 else "journey-2.0",
        prompt_version="journey-blind-v3" if v3 else PROMPT_VERSION,
        execution_status=report["execution_status"],
    )
    report.update(
        run_id=report["id"],
        snapshot_id=digest(snapshot),
        snapshot=snapshot,
        parent_id=parent,
        metric_version=snapshot["metric_version"],
        prompt_version=snapshot["prompt_version"],
        evidence=evidence,
        findings=findings,
        warnings=warnings,
        data_quality=quality,
    )
    if v3:
        from .journey_v3 import augment

        augment(report)
        snapshot["feature_digest"]=digest([report["features"],report["missing_reasons"]])
        report["snapshot_id"]=digest(snapshot)
    return report


def replay(old, changes=None):
    if old.get("report_schema_version") not in (2, 3) or "snapshot" not in old:
        raise ValueError("需要包含逐屏记录的 v2 或 v3 单链路")
    s = old["snapshot"]
    if digest(s) != old["snapshot_id"]:
        raise ValueError("快照摘要不匹配")
    req = JourneyFunnelRequest.model_validate(s["request"])
    if changes:
        remaining = set(changes)
        for step in req.steps:
            key = step.step_id or f"s{step.step_index}"
            if key in changes:
                if (
                    req.report_schema_version == 3
                    and isinstance(changes[key], dict)
                    and "quote_inputs" in changes[key]
                ):
                    if set(changes[key]) - {
                        "quote_inputs",
                        "scenario",
                        "condition_scope",
                    }:
                        raise ValueError("重放仅可修改核价及适用条件")
                    req.steps[req.steps.index(step)] = type(step).model_validate(
                        {
                            **step.model_dump(),
                            **changes[key],
                            "synthetic_reference_fen": None,
                            "revision": step.revision + 1,
                        }
                    )
                    remaining.remove(key)
                    continue
                if req.report_schema_version == 3:
                    step.synthetic_reference_fen = None
                    step.quote_inputs = None
                    step.revision += 1
                step.scenario = (
                    Scenario.model_validate(changes[key])
                    if changes[key] is not None
                    else None
                )
                remaining.remove(key)
        if remaining:
            raise ValueError("未识别的步骤 ID")
    result = aggregate_journey_records(
        deepcopy(s["events"]),
        req.steps,
        req.personas,
        journey_name=req.journey_name,
        app_platform=req.app_platform,
        ground_truth_ledger=req.ground_truth_ledger,
        seed=req.seed,
        chat_model=s["model"]["name"],
        confirmed_sku=req.confirmed_sku,
        version=req.report_schema_version,
        cancelled=s["execution_status"] == "cancelled",
        policy=(req.min_pair_ess, req.min_weight_coverage),
    )
    freeze(result, req, s["quality"], old["id"], s["model"])
    result["revision_type"] = "仅重算账本" if changes else "指标重放"
    if old.get("demo"):
        result["demo"] = old["demo"]
    return result


def history(item):
    if item.get("report_schema_version") not in (2, 3):
        return dict(item, adapter="legacy_v1", migration_notice="旧口径，未做同人校正")
    for r in [item["journey_a"], item["journey_b"]] if "journey_a" in item else [item]:
        for m in r["steps"]:
            if m["material_id"] and not storage.get_material(m["material_id"]):
                m.update(raw_url=None, material_status="原图不可用")
    return item


def markdown(result):
    lines = ["# 逐屏修改单", result.get("demo", "探索性模拟，不代表真实成交。")]
    if "comparison" in result:
        lines.append(result["comparison"]["summary_zh"])
    for r in (
        [result["journey_a"], result["journey_b"]]
        if "journey_a" in result
        else [result]
    ):
        lines.extend(["## " + r["journey_name"], r["snapshot_id"], *r["warnings"]])
        if r.get("report_schema_version") == 3:
            lines.append(f"分析 ID {r['id']} · {r['metric_version']} · CNY 分")
            for key, value in r["features"].items():
                lines.append(
                    f"- {key}  {value if value is not None else r['missing_reasons'][key]}"
                )
        if not r["findings"]:
            lines.append("缺少可定位的问题证据。")
        for f in r["findings"]:
            lines.extend(
                [
                    f"### 第 {f['step_index']} 屏",
                    f["fact"],
                    f["concern"],
                    f["suggestion"],
                    f["verify"],
                    "涉及人群 " + "、".join(f["affected"] or ["未知"]),
                    "相反样本 " + "、".join(f["counterexamples"] or ["未观察到"]),
                ]
            )
            for e in r["evidence"]:
                if e["evidence_id"] in f["evidence_ids"]:
                    lines.append(
                        f"- {stamp(e['timestamp_ms'])} {e['evidence_id']} {e['text']}"
                    )
    return "\n\n".join(lines)

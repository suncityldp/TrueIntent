from collections import Counter

from . import storage
from .journey_metrics import amount, dec, fraction, mean, mismatch


def compare(a, b, request):
    from .journey_funnel import _weighted_paired_diff_se

    w = {p.id: dec(p.weight) for p in request.personas}
    left, right = ([*r["steps"]] for r in (a, b))
    differences = []
    confounds = []
    for field in ("app_platform", "ground_truth_ledger", "confirmed_sku"):
        if getattr(request.journey_a, field) != getattr(request.journey_b, field):
            confounds.append(field)
    ids = [s.step_id for s in request.journey_a.steps]
    aligned = all(ids) and ids == [s.step_id for s in request.journey_b.steps]
    if not aligned:
        confounds.append("缺少一致的事件 ID 或顺序改变")
    target = request.target_step_id or ids[0]
    if aligned:
        for x, y in zip(left, right):
            if request.report_schema_version == 3:
                for field in (
                    "reading_mode",
                    "quote_inputs",
                    "synthetic_reference_fen",
                    "condition_scope",
                ):
                    if x.get(field) != y.get(field):
                        confounds.append(f"第 {x['step_index']} 屏 {field}")
            for k in (
                "sku_id",
                "specification",
                "quantity",
                "currency",
                "unit",
                "optional_services",
                "quote_type",
                "scenario",
                "user_action_taken",
                "stage_type",
                "visible_price_text",
                "visible_summary",
                "image_hash",
            ):
                if x[k] != y[k]:
                    label = f"第 {x['step_index']} 屏 {k}"
                    differences.append(label)
                    if (
                        k not in ("visible_price_text", "visible_summary", "image_hash")
                        or x["step_id"] != target
                    ):
                        confounds.append(label)
    if request.factor and aligned and not a["snapshot"]["model"]["vision"]:
        differences.append("纯文字复测，不评价字号或位置")
        if not any(
            x.endswith(("visible_price_text", "visible_summary")) for x in differences
        ):
            confounds.append("无可见文字修改")
    if request.parent_id:
        parent = storage.get_journey_eval(request.parent_id)
        if not parent or "snapshot" not in parent:
            confounds.append("原报告不可核对")
        else:
            old = parent["snapshot"]
            for k in (
                "personas",
                "seed",
                "cautious_prior",
                "ground_truth_ledger",
                "confirmed_sku",
                "app_platform",
            ):
                if old["request"][k] != a["snapshot"]["request"][k]:
                    confounds.append("原方案 " + k)
            for k in ("name", "temperature", "prior", "vision"):
                if old["model"][k] != a["snapshot"]["model"][k]:
                    confounds.append("模型或先验 " + k)
            if old["request"]["steps"] != a["snapshot"]["request"]["steps"]:
                confounds.append("原方案步骤或素材已变")
    if not target or target not in ids or not request.factor:
        confounds.append("未锁定披露目标")
    if not differences:
        confounds.append("无可见修改")
    if any(not x["sku_id"] for x in left):
        confounds.append("商品未确认")
    ta, tb = ({t["persona_id"]: t for t in r["persona_trajectories"]} for r in (a, b))
    metrics = {}

    def metric(key, label, formula, why=None, points=False):
        delta = {}
        excluded = Counter()
        for p in w:
            v = None if why else formula(p)
            if v is None:
                excluded[why or "缺少两侧有效观测"] += 1
            else:
                delta[p] = dec(v)
        avg = mean(delta, w)
        _, se = (
            _weighted_paired_diff_se(
                [float(x) for x in delta.values()], [w[p] for p in delta]
            )
            if delta
            else (None, None)
        )
        metrics[key] = dict(
            label=label,
            value=(float(avg * 100) if points else amount(avg))
            if avg is not None
            else None,
            pair_count=len(delta),
            panel_count=len(w),
            weighted_coverage=fraction(delta, w, w)["share"],
            excluded=dict(excluded),
            paired_se=se,
            paired_ids=list(delta),
        )
        return float(avg) if avg is not None else None, se

    def known(p):
        return not ta[p]["unknown"] and not tb[p]["unknown"]

    comp, se = metric(
        "completion",
        "模拟完成 B−A（百分点）",
        lambda p: (
            int(tb[p]["completed"]) - int(ta[p]["completed"]) if known(p) else None
        ),
        points=True,
    )
    metric(
        "exit",
        "主动退出 B−A（百分点）",
        lambda p: (
            int(ta[p]["completed"]) - int(tb[p]["completed"]) if known(p) else None
        ),
        points=True,
    )

    def issue(i):
        return "事件未对齐" if not aligned else mismatch(left[i], right[i])

    def gap(p):
        x, y = left[0]["quotes"][p]["gap"], right[0]["quotes"][p]["gap"]
        return abs(dec(x)) - abs(dec(y)) if x is not None and y is not None else None

    metric("mae", "首屏绝对误差改善 A−B", gap, issue(0))

    def value(t, p, i, key):
        return next(
            (
                e["response"][key]
                for e in t[p]["events"]
                if e["step_index"] == i and e["status"] == "ok"
            ),
            None,
        )

    def diff(p, i, key):
        x = value(ta, p, left[i]["step_index"], key)
        y = value(tb, p, right[i]["step_index"], key)
        return dec(y) - dec(x) if x is not None and y is not None else None

    intent, ise = metric(
        "intent", "末屏意向 B−A", lambda p: diff(p, -1, "intent_score_0_100"), issue(-1)
    )
    for i, s in enumerate(left):
        metric(
            "price_" + s["step_id"],
            f"第 {s['step_index']} 屏感知价 B−A",
            lambda p: diff(p, i, "perceived_price_now"),
            issue(i),
        )

    def comprehension(p):
        i = ids.index(target)
        x = value(ta, p, left[i]["step_index"], "condition_understood")
        y = value(tb, p, right[i]["step_index"], "condition_understood")
        return int(y) - int(x) if x is not None and y is not None else None

    metric(
        "condition",
        "目标条件漏读改善 A−B（百分点）",
        comprehension,
        issue(ids.index(target))
        if target in ids and request.factor == "资格"
        else "未锁定关键条件",
        True,
    )
    eligible = (
        aligned
        and not confounds
        and not (a["unknown_share"] or b["unknown_share"])
        and a["effective_sample_size"] >= 3
    )
    signal = bool(eligible and se is not None and se > 0 and abs(comp) > 1.96 * se)
    observed = (
        request.journey_b.id
        if comp and comp > 0
        else request.journey_a.id
        if comp
        else None
    )
    bounds = [
        float((dec(b["completion_bounds"][0]) - dec(a["completion_bounds"][1])) * 100),
        float((dec(b["completion_bounds"][1]) - dec(a["completion_bounds"][0])) * 100),
    ]
    leader = observed if signal else None
    summary = (
        "暂无法区分" if not signal else f"模拟完成差高于本面板噪声带，方向 {leader}"
    )
    if comp is not None:
        summary += f"。模拟完成 B−A {comp * 100:+.2f} 个百分点。"
    if (
        request.report_schema_version == 1
        and not a["unknown_share"]
        and not b["unknown_share"]
    ):
        leader = observed
        summary += "旧字段 leader_id 仅表示观测方向。"
    extra = {}
    if request.report_schema_version == 3:

        def condition_issues(report):
            return {
                c["condition_id"]: c["text"]
                for c in report["condition_audit"]
                if c["disclosure_state"] != "disclosed"
                or c["review_state"] != "confirmed"
            }

        ia, ib = condition_issues(a), condition_issues(b)
        diff = {"added": [], "resolved": [], "remaining": [], "incomparable": []}
        for key in sorted(ia.keys() | ib.keys()):
            status = (
                "incomparable"
                if confounds
                else "added"
                if key not in ia
                else "resolved"
                if key not in ib
                else "remaining"
            )
            diff[status].append(ia.get(key) or ib[key])
        extra["condition_changes"] = diff
    return dict(
        **extra,
        single_variable=not confounds,
        changes=differences,
        confounds=confounds,
        target_step_id=target,
        factor=request.factor,
        metrics=metrics,
        completion_bounds_pp=bounds,
        terminal_completion_diff_b_minus_a_pp=metrics["completion"]["value"],
        terminal_completion_diff_a_minus_b=-comp if comp is not None else None,
        final_intent_diff_a_minus_b=-intent if intent is not None else None,
        final_intent_paired_se=ise,
        paired_count=metrics["completion"]["pair_count"],
        paired_weight_share=metrics["completion"]["weighted_coverage"],
        terminal_completion_paired_se=se,
        leader_id=leader,
        observed_direction=observed,
        summary_zh=summary,
        noise_verdict="insufficient_data"
        if comp is None
        else "signal_above_noise"
        if signal
        else "noisy_indeterminate",
    )

"""Post-exposure journey metrics. The natural prompt cannot access this audit."""

from collections import Counter

from .journey_metrics import amount, dec, fraction, mean, mismatch, quote_scope

VERSION = "journey-3.0"
COLUMNS = (
    "first_signed_gap_fen",
    "first_mae_fen",
    "first_under_share",
    "first_over_share",
    "first_mean_under_fen",
    "verified_share",
    "unverified_share",
    "price_unknown_rate",
    "first_comparable_share",
    "max_adjacent_delta_fen",
    "paired_coverage",
    "pair_ess",
    "has_rankable_pair",
    "first_condition_step",
    "last_condition_step",
    "complete_disclosure_step",
    "required_condition_count",
    "unseen_condition_count",
    "late_condition_count",
)
REASONS = {
    "no_adjacent_step",
    "different_sku",
    "insufficient_ess",
    "low_coverage",
    "unverified_quote",
    "unknown_perception",
    "capture_failed",
    "not_applicable",
    "never_disclosed",
    "legacy_unavailable",
    "no_denominator",
    "different_scope",
    "incomplete_coverage",
}


def known_attributes(attributes):
    """Only canonical tri-state self-reports or minimal shipping context."""
    names = {
        "member": ("member", "is_member", "会员", "是否会员"),
        "has_coupon": ("has_coupon", "已领店铺券", "已领券"),
        "has_old_device": ("has_old_device", "是否有旧机"),
    }
    result = {}
    for key, aliases in names.items():
        value = next(
            (attributes[a].strip().lower() for a in aliases if a in attributes), ""
        )
        result[key] = (
            True
            if value in {"是", "有", "已领", "有旧机", "会员", "true", "yes", "1"}
            else False
            if value in {"否", "无", "未领", "无旧机", "非会员", "false", "no", "0"}
            else None
        )
    region = attributes.get("region", attributes.get("地区"))
    if region:
        result["region"] = region
    return result


def _ref(step, pid):
    """Separate rule estimates from the independent same-scope reference."""
    if step.get("synthetic_reference_fen") is not None:
        return "synthetic", step["synthetic_reference_fen"]
    inputs = step.get("quote_inputs") or {}
    raw = inputs.get(pid, inputs.get("*"))
    if not raw:
        return "unverified", None
    from .quote_v2 import QuoteV2, evaluate_quote

    q = QuoteV2.model_validate(raw)
    if (
        len(q.lines) != 1
        or q.lines[0].sku_id != step["sku_id"]
        or q.lines[0].quantity != step["quantity"]
        or step["currency"] != "CNY"
        or step["quote_type"] != "total"
        or (
            step["specification"] and q.scope and q.scope.specs != step["specification"]
        )
    ):
        return "unknown_scope", None
    result = evaluate_quote(q)
    state = result["verification_state"]
    return state, result.get("verified_price_fen") if state == "verified" else None


def _price_audit(steps, trajectories):
    w = {t["persona_id"]: dec(t["weight"]) for t in trajectories}
    events = {
        (e["persona_id"], e["step_index"]): e for t in trajectories for e in t["events"]
    }
    for i, s in enumerate(steps):
        entered = {p for p in w if (p, s["step_index"]) in events}
        failures = {p for p in entered if events[p, s["step_index"]]["status"] != "ok"}
        verified = set()
        unknown = set()
        gaps = {}
        for p, row in s["quotes"].items():
            state, reference = _ref(s, p)
            row.update(
                verification_state=state,
                reference_fen=reference,
                estimated_total_fen=int(dec(row["final_price"]) * 100)
                if row["final_price"] is not None
                else row.get("estimated_total_fen"),
                estimate_status=row["status"],
                status=state,
                final_price=amount(dec(reference) / 100)
                if reference is not None
                else None,
                gap=None,
            )
            row.pop("decomposition", None)
            row.pop("possible_gap", None)
            scope, _ = quote_scope(s, p)
            if scope:
                row["group"] = scope["eligibility"] or "unknown"
            if p not in entered:
                continue
            if reference is not None:
                verified.add(p)
            if row["perceived"] is None:
                if p not in failures:
                    unknown.add(p)
                continue
            if reference is None or s["quote_type"] != "total":
                continue
            d = reference - dec(row["perceived"]) * 100
            gaps[p] = d
            row.update(gap=amount(d / 100), gap_fen=float(d))
            if (
                i
                and not mismatch(steps[i - 1], s)
                and quote_scope(steps[i - 1], p) == quote_scope(s, p)
            ):
                previous = steps[i - 1]["quotes"][p]
                if previous.get("gap_fen") is not None:
                    dt = reference - previous["reference_fen"]
                    correction = dec(previous["gap_fen"]) - d
                    row["decomposition"] = {
                        "delta_t_fen": dt,
                        "correction_fen": float(correction),
                        "delta_p_fen": float(dt + correction),
                        "delta_t": amount(dec(dt) / 100),
                        "label": "参考价变化与理解修正" if dt else "理解变化",
                    }

        def avg(vals):
            v = mean(vals, w)
            return None if v is None else float(v)

        under = {p: d for p, d in gaps.items() if d > 0}
        over = {p: d for p, d in gaps.items() if d < 0}
        distribution = {
            "signed_gap_fen": avg(gaps),
            "mae_fen": avg({p: abs(d) for p, d in gaps.items()}),
            "mean_under_fen": avg({p: max(0, d) for p, d in gaps.items()}),
            "conditional_mean_under_fen": avg(under),
            "under_share": fraction(under, gaps, w)["share"],
            "over_share": fraction(over, gaps, w)["share"],
            "comparable": fraction(gaps, entered, w),
            "verified": fraction(verified, entered, w),
            "unknown": fraction(unknown, entered, w),
            "failed": fraction(failures, entered, w),
            "exits": fraction(
                [
                    p
                    for p in entered - failures
                    if events[p, s["step_index"]]["response"]["step_action"]
                    == "abandon"
                ],
                entered,
                w,
            ),
            "panel_comparable": fraction(gaps, w, w),
            "panel_verified": fraction(verified, w, w),
            "panel_unknown": fraction(unknown, w, w),
            "reason": None
            if gaps
            else "no_denominator"
            if not entered
            else "unverified_quote"
            if not verified
            else "unknown_perception",
        }
        states = {r["verification_state"] for r in s["quotes"].values()}
        s.update(
            quote_status=next(iter(states)) if len(states) == 1 else "mixed",
            distribution=distribution,
            verifiable=distribution["verified"],
            unverifiable=fraction(entered - verified, entered, w),
            price_unknown_share=distribution["unknown"]["share"],
            underestimated=fraction(under, gaps, w),
            overestimated=fraction(over, gaps, w),
            mean_signed_gap=amount(mean(gaps, w) / 100) if gaps else None,
            mae=amount(mean({p: abs(d) for p, d in gaps.items()}, w) / 100)
            if gaps
            else None,
        )
        if i:
            pair = s["vs_previous"]
            deltas = {
                p["persona_id"]: dec(s["quotes"][p["persona_id"]]["perceived"]) * 100
                - dec(steps[i - 1]["quotes"][p["persona_id"]]["perceived"]) * 100
                for p in pair["pairs"]
            }
            pair["delta_fen"] = avg(deltas)


def _disclosure(report):
    from .journey_funnel import digest

    steps = report["steps"]
    first = steps[0]
    panel = {t["persona_id"]: t for t in report["persona_trajectories"]}
    conditions = []
    findings = []
    for check in first["conditions"]:
        text = check["text"]
        required = next(
            (
                s["step_index"]
                for s in steps
                if s.get("scenario") and text in s["scenario"]["conditions"]
            ),
            first["step_index"],
        )
        origin = next(s for s in steps if s["step_index"] == required)
        opts = (origin.get("condition_scope") or {}).get(text, {})
        due = opts.get("required_by_step") or required
        applies = opts.get("applies_to") or {}
        affected = [p for p in panel if not applies or applies.get(p) is True]
        pending = [p for p in panel if applies and applies.get(p) is None]
        if not affected and not pending:
            continue
        scoped = [s for s in steps if s["sku_id"] == origin["sku_id"]]
        matches = [(s, c) for s in scoped for c in s["conditions"] if c["text"] == text]
        seen = [s for s, c in matches if c["status"] == "disclosed"]
        denied = [s for s, c in matches if c["status"] == "contradicted"]
        uncertain = any(c["status"] == "unknown" for s, c in matches)
        coverage = all(
            s["coverage"] in {"screen", "complete", "full"}
            and s["reviewed"]
            and s["input_mode"] != "price_only"
            for s in scoped
        )
        start = seen[0]["step_index"] if seen else None
        state = (
            "contradicted"
            if denied
            else "unseen"
            if not seen
            else "late"
            if start > due
            else "disclosed"
        )
        refs = list(
            dict.fromkeys(
                e for s in [origin, *seen, *denied] for e in s["evidence_ids"]
            )
        )
        cid = digest([origin["sku_id"], text])[:24]
        review = (
            "confirmed" if coverage and not pending and not uncertain else "pending"
        )
        conditions.append(
            {
                "text": text,
                "condition_id": cid,
                "applies_to": affected,
                "unknown_applicability": pending,
                "required_by_step": due,
                "first_seen_step": start,
                "last_seen_step": seen[-1]["step_index"] if seen else None,
                "evidence_refs": refs,
                "coverage_state": "complete" if coverage else "partial",
                "disclosure_state": state,
                "review_state": review,
                "observed_path": {
                    p: [
                        s["step_index"]
                        for s in seen
                        if s["step_index"] in panel[p]["reached_steps"]
                    ]
                    for p in affected
                },
            }
        )
        if state == "disclosed" and review == "confirmed":
            continue
        title = {
            "unseen": "关键条件未见",
            "late": "关键条件晚见",
            "contradicted": "条件表述矛盾",
            "disclosed": "适用性待核",
        }[state]
        code = (
            "incomplete_coverage"
            if review == "pending"
            else "missing_condition"
            if state == "unseen"
            else state + "_condition"
        )
        findings.append(
            {
                "condition_id": cid,
                "code": code,
                "step_index": due,
                "fact": f"{title} · 在已采集的同款 {len(scoped)} 屏中核查「{text}」"
                + (f"。首见第 {start} 屏" if start else ""),
                "concern": "需补证" if review == "pending" else "需改稿",
                "original": origin["visible_summary"] or origin["visible_price_text"],
                "suggestion": f"补采并确认「{text}」的适用范围"
                if review == "pending"
                else f"请在第 {due} 屏价格旁写明「{text}」",
                "verify": "固定角色和核价情景，复查首见屏与理解误差",
                "priority": 1,
                "evidence_ids": refs,
                "affected": affected,
                "counterexamples": [],
            }
        )
    report["condition_audit"] = conditions
    report["undisclosed_in_sample"] = [
        c["text"] for c in conditions if c["first_seen_step"] is None
    ]
    report["first_disclosure"] = {
        c["text"]: c["first_seen_step"]
        for c in conditions
        if c["first_seen_step"] is not None
    }
    report["findings"] = findings + [
        f for f in report["findings"] if "original" not in f
    ]


def feature_values(report):
    steps = report["steps"]
    first = steps[0]["distribution"]
    conditions = report["condition_audit"]
    seen = [
        c["first_seen_step"] for c in conditions if c["first_seen_step"] is not None
    ]
    complete = (
        bool(seen)
        and len(seen) == len(conditions)
        and all(
            c["review_state"] == "confirmed" and c["disclosure_state"] != "contradicted"
            for c in conditions
        )
    )
    pairs = [s["vs_previous"] for s in steps[1:]]
    best = max(
        (p for p in pairs if p["rankable"]),
        key=lambda p: (p["delta_fen"], p["weighted_coverage"]),
        default=None,
    )
    verified = first["verified"]["share"]
    features = {
        "first_signed_gap_fen": first["signed_gap_fen"],
        "first_mae_fen": first["mae_fen"],
        "first_under_share": first["under_share"],
        "first_over_share": first["over_share"],
        "first_mean_under_fen": first["mean_under_fen"],
        "verified_share": verified,
        "unverified_share": 1 - verified if verified is not None else None,
        "price_unknown_rate": first["unknown"]["share"],
        "first_comparable_share": first["comparable"]["share"],
        "max_adjacent_delta_fen": max(0, best["delta_fen"]) if best else None,
        "paired_coverage": best["weighted_coverage"] if best else None,
        "pair_ess": best["pair_ess"] if best else None,
        "has_rankable_pair": int(bool(best)),
        "first_condition_step": min(seen, default=None),
        "last_condition_step": max(seen, default=None),
        "complete_disclosure_step": max(seen) if complete else None,
        "required_condition_count": len(conditions),
        "unseen_condition_count": len(conditions) - len(seen),
        "late_condition_count": sum(
            c["disclosure_state"] == "late" for c in conditions
        ),
    }
    reasons = {}
    if not best:
        excluded = Counter()
        for p in pairs:
            excluded.update(p["excluded"])
        reason = (
            "no_adjacent_step"
            if not pairs
            else "different_sku"
            if excluded["sku_id_changed"] or excluded["unconfirmed_sku"]
            else "different_scope"
            if any(k.endswith("_changed") for k in excluded)
            else "unknown_perception"
            if not any(p["pair_count"] for p in pairs)
            else "insufficient_ess"
            if not any(
                (p["pair_ess"] or 0) >= report["display_policy"]["min_pair_ess"]
                for p in pairs
            )
            else "low_coverage"
        )
        reasons.update(dict.fromkeys(COLUMNS[9:12], reason))
    for k in COLUMNS[:9]:
        if features[k] is None:
            reasons[k] = first["reason"] or "no_denominator"
    for k in COLUMNS[13:16]:
        if features[k] is None:
            reasons[k] = (
                "not_applicable"
                if not conditions
                else "never_disclosed"
                if len(seen) != len(conditions)
                else "incomplete_coverage"
            )
    if all(s["coverage"] == "capture_failed" for s in steps):
        for k in COLUMNS[13:]:
            features[k] = None
            reasons[k] = "capture_failed"
    return features, reasons


def augment(report):
    _price_audit(report["steps"], report["persona_trajectories"])
    _disclosure(report)
    if any(s.get("synthetic_reference_fen") is not None for s in report["steps"]):
        report["demo"] = "合成测试参照价 · 不代表真实核价"
        report["warnings"].append(report["demo"])
    report["reading_modes"] = dict(
        Counter(s.get("reading_mode", "natural") for s in report["steps"])
    )
    report["features"], report["missing_reasons"] = feature_values(report)

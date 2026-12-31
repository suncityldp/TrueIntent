"""Terminal outcomes and paired estimates from frozen step events."""

from collections import Counter, defaultdict
from decimal import Decimal

from .pricing import money


def dec(x):
    return Decimal(str(x))


def amount(value):
    return float(money(value)) if value is not None else None


def mean(values, weights):
    usable = {p: dec(v) for p, v in values.items() if v is not None}
    if usable:
        return sum(v * weights[p] for p, v in usable.items()) / sum(
            weights[p] for p in usable
        )


def fraction(ids, base, weights):
    num = sum(weights[p] for p in ids)
    den = sum(weights[p] for p in base)
    return dict(
        count=len(ids),
        denominator_count=len(base),
        weight=float(num),
        denominator_weight=float(den),
        share=float(num / den) if den else None,
        reason=None if den else "无有效分母",
    )


def mismatch(left, right):
    for key in (
        "currency",
        "quantity",
        "unit",
        "quote_type",
        "optional_services",
        "sku_id",
        "specification",
    ):
        if left.get(key) != right.get(key):
            return key + "_changed"
    if not left.get("sku_id"):
        return "unconfirmed_sku"


def quote_scope(step, pid):
    inputs = step.get("quote_inputs") or {}
    item = inputs.get(pid, inputs.get("*")) or {}
    return (item.get("scope"), step.get("reading_mode", "natural"))


def paired(a, b, base, current, weights, policy, exited):
    reason = mismatch(base, current)
    diff = {p: b[p] - a[p] for p in a if p in b}
    raw = mean(diff, weights)
    excluded = Counter()
    for p in weights:
        if p not in diff:
            excluded[
                "exited_before_step"
                if p in exited
                else "missing_base"
                if p not in a
                else "missing_current"
            ] += 1
        elif reason:
            excluded[reason] += 1
        elif quote_scope(base, p) != quote_scope(current, p):
            excluded["scope_changed"] += 1
            del diff[p]
    if reason:
        diff = {}
    n = len(diff)
    mass = sum(weights[p] for p in diff)
    W = sum(weights.values())
    coverage = float(mass / W)
    ess = float(mass**2 / sum(weights[p] ** 2 for p in diff)) if n else None
    low = []
    if ess is not None and ess < policy[0]:
        low.append("ESS 不足")
    if coverage < policy[1]:
        low.append("权重覆盖不足")
    state = (
        "unavailable"
        if not n
        else "individual_only"
        if n == 1
        else "low_coverage"
        if low
        else "rankable"
    )
    start = mean({p: a[p] for p in diff}, weights)
    end = mean({p: b[p] for p in diff}, weights)
    change = mean(diff, weights)
    cross = mean(b, weights) - mean(a, weights) if a and b else None
    directions = {
        name: fraction(
            [p for p, d in diff.items() if (d > 0) - (d < 0) == sign], diff, weights
        )
        for name, sign in (("up", 1), ("flat", 0), ("down", -1))
    }
    return dict(
        base_step_index=base["step_index"],
        pair_count=n,
        panel_count=len(weights),
        paired_weight=float(mass),
        panel_weight=float(W),
        panel_coverage=n / len(weights),
        weighted_coverage=coverage,
        pair_ess=ess,
        display_state=state,
        limitations=low,
        excluded=dict(excluded),
        rankable=state == "rankable",
        raw_person_delta=amount(raw),
        base_mean=amount(start),
        current_mean=amount(end),
        delta=amount(change),
        relative_delta=float(change / start) if start else None,
        cross_sectional_delta=amount(cross),
        positive_burden=amount(mean({p: max(d, 0) for p, d in diff.items()}, weights)),
        directions=directions,
        **{k + "_share": v["share"] for k, v in directions.items()},
        composition=amount(start - mean(a, weights)) if start is not None else None,
        pairs=[
            dict(persona_id=p, base=amount(a[p]), current=amount(b[p]), delta=amount(d))
            for p, d in diff.items()
        ],
    )


def summarize(records, steps, personas, ledger, cancelled, version, policy):
    w = {p.id: dec(p.weight) for p in personas}
    panel = set(w)
    W = sum(w.values())
    grouped = defaultdict(list)
    for record in records:
        grouped[record["persona_id"]].append(record)
    indexes = [s.step_index for s in steps]
    by_step = defaultdict(dict)
    trajectories = []
    groups = defaultdict(set)
    frictions = Counter()
    for persona in personas:
        pid = persona.id
        events = sorted(grouped[pid], key=lambda e: e["step_index"])
        outcome = "cancelled" if cancelled else "technical_failure"
        valid = []
        tags = []
        for i, event in enumerate(events):
            if (
                i >= len(steps)
                or event["step_index"] != indexes[i]
                or (i + 1 < len(events) and events[i + 1]["step_index"] == indexes[i])
            ):
                outcome = "invalid_response"
                break
            if event["status"] == "ok" and event["response"]["step_action"] not in (
                "continue",
                "hesitate_continue",
                "abandon",
                "backtrack",
            ):
                outcome = "invalid_response"
                break
            by_step[indexes[i]][pid] = event
            if event["status"] != "ok":
                outcome = (
                    event["status"]
                    if event["status"] in {"invalid_response", "cancelled"}
                    else "technical_failure"
                )
                break
            resp = event["response"]
            valid.append(event)
            tags.extend(resp["friction_tags"])
            if resp["step_action"] in ("abandon", "backtrack"):
                outcome = (
                    "abandoned" if resp["step_action"] == "abandon" else "needs_review"
                )
                break
            if i == len(steps) - 1:
                outcome = (
                    "completed" if len(events) == len(steps) else "invalid_response"
                )
        groups[outcome].add(pid)
        frictions.update(tags)
        prices = [r["response"]["perceived_price_now"] for r in valid]
        last = next((x for x in reversed(prices) if x is not None), None)
        trajectories.append(
            dict(
                persona_id=pid,
                segment=persona.segment,
                weight=persona.weight,
                outcome=outcome,
                completed=outcome == "completed",
                unknown=outcome not in ("completed", "abandoned"),
                reached_steps=[r["step_index"] for r in valid],
                abandoned_at_step=valid[-1]["step_index"]
                if outcome == "abandoned"
                else None,
                initial_perceived_price=prices[0] if prices else None,
                last_observed_price=last,
                last_perceived_price=last,
                final_intent_0_100=valid[-1]["response"]["intent_score_0_100"]
                if valid
                else None,
                frictions=list(dict.fromkeys(tags)),
                events=events,
                valid_events=len(valid),
            )
        )
    known = groups["completed"] | groups["abandoned"]
    outcomes = {
        k: fraction(groups[k], panel, w)
        for k in (
            "completed",
            "abandoned",
            "needs_review",
            "technical_failure",
            "invalid_response",
            "cancelled",
        )
    }
    outcomes["unknown"] = fraction(panel - known, panel, w)
    outcomes["known_completion"] = fraction(groups["completed"], known, w)
    assert sum(sum(w[p] for p in ids) for ids in groups.values()) == W
    C = outcomes["completed"]["share"]
    A = outcomes["abandoned"]["share"]
    U = outcomes["unknown"]["share"]
    metrics, quotes = [], []
    for i, step in enumerate(steps):
        entered = by_step[step.step_index]
        answers = {p: r["response"] for p, r in entered.items() if r["status"] == "ok"}
        prices = {
            p: dec(r["perceived_price_now"])
            for p, r in answers.items()
            if r["perceived_price_now"] is not None
        }
        quotes.append(prices)
        actions = {
            action: {p for p, r in answers.items() if r["step_action"] == action}
            for action in ("continue", "hesitate_continue", "abandon", "backtrack")
        }
        exited = actions["abandon"]
        hes = actions["hesitate_continue"]
        counts = dict(
            entered=fraction(entered, panel, w),
            answered=fraction(answers, panel, w),
            continued=fraction(actions["continue"] | hes, panel, w),
            abandoned=fraction(exited, answers, w),
            panel_exit=fraction(exited, panel, w),
            price_unknown=fraction(answers.keys() - prices.keys(), answers, w),
            price=fraction(prices, panel, w),
            backtrack=fraction(actions["backtrack"], answers, w),
            hesitation=fraction(hes, answers, w),
            failed=fraction(entered.keys() - answers.keys(), panel, w),
        )
        tags = Counter(tag for r in answers.values() for tag in r["friction_tags"])
        samples = [
            dict(
                persona_id=p,
                segment=entered[p].get("segment", ""),
                step_action=r["step_action"],
                quote=r["natural_response"],
            )
            for p, r in answers.items()
            if r["natural_response"]
        ]
        metrics.append(
            dict(
                **step.model_dump(mode="json", exclude={"step_id"}),
                step_id=step.step_id or f"s{step.step_index}",
                raw_url=f"/api/materials/images/{step.material_id}/raw"
                if step.material_id
                else None,
                counts=counts,
                entered_count=len(entered),
                entered_share=counts["entered"]["share"],
                answered_count=len(answers),
                continued_count=counts["continued"]["count"],
                continued_share=counts["continued"]["share"],
                abandoned_count=len(exited),
                step_dropoff_rate=counts["abandoned"]["share"],
                panel_dropoff_share=counts["panel_exit"]["share"],
                price_unknown_share=counts["price_unknown"]["share"],
                hesitate_or_backtrack_rate=fraction(
                    hes | actions["backtrack"], answers, w
                )["share"],
                mean_intent_score_0_100=amount(
                    mean({p: r["intent_score_0_100"] for p, r in answers.items()}, w)
                ),
                mean_direct_intent_score=amount(
                    mean({p: r["direct_intent_score"] for p, r in answers.items()}, w)
                ),
                mean_perceived_price=amount(mean(prices, w)),
                top_friction_tags=[list(x) for x in tags.most_common(5)],
                sample_quotes=samples,
            )
        )
    for i, m in enumerate(metrics):
        exited = {
            t["persona_id"]
            for t in trajectories
            if t["abandoned_at_step"] is not None
            and t["abandoned_at_step"] < m["step_index"]
        }
        for key, idx in (("vs_first", 0), ("vs_previous", i - 1)):
            m[key] = (
                paired(quotes[idx], quotes[i], metrics[idx], m, w, policy, exited)
                if i
                else None
            )
        first = m["vs_first"] or {}
        m.update(
            price_shock_vs_step1=first.get(
                "raw_person_delta" if version == 1 else "delta"
            ),
            price_pair_count=first.get("pair_count", 0),
            price_composition_change=first.get("composition"),
            cross_sectional_delta=first.get("cross_sectional_delta"),
            price_shock_pct_vs_step1=first.get("relative_delta"),
        )
        if version == 1 and first and first["excluded"].get("unconfirmed_sku"):
            common = quotes[i].keys() & quotes[0].keys()
            m["price_pair_count"] = len(common)
            if common:
                m["price_composition_change"] = amount(
                    mean({p: quotes[0][p] for p in common}, w) - mean(quotes[0], w)
                )
    ranks = {}
    for key, field in (
        ("vs_previous", "max_adjacent_shock_step"),
        ("vs_first", "max_price_shock_step"),
    ):
        eligible = [m for m in metrics[1:] if m[key]["rankable"]]
        candidates = [m for m in eligible if m[key]["delta"] > 0]
        ranks[field] = max(
            candidates,
            key=lambda m: (
                m[key]["delta"],
                m[key]["weighted_coverage"],
                -m["step_index"],
            ),
            default=None,
        )
        ranks[key + "_state"] = (
            "increase"
            if candidates
            else "insufficient"
            if not eligible
            else "decrease"
            if all(m[key]["delta"] < 0 for m in eligible)
            else "unchanged"
            if all(m[key]["flat_share"] == 1 for m in eligible)
            else "no_mean_increase"
        )
    gap = None
    if ledger and version == 1:
        gap = dict(
            true_net_price=ledger.true_net_price,
            reference_only=True,
            step1_mean_perceived_price=metrics[0]["mean_perceived_price"],
            terminal_mean_perceived_price=metrics[-1]["mean_perceived_price"],
            initial_optimism_gap=amount(dec(ledger.true_net_price) - mean(quotes[0], w))
            if quotes[0]
            else None,
            terminal_gap=amount(dec(ledger.true_net_price) - mean(quotes[-1], w))
            if quotes[-1]
            else None,
        )
    top = max(
        (m for m in metrics if m["abandoned_count"]),
        key=lambda m: (
            m["panel_dropoff_share"],
            m["step_dropoff_rate"],
            -m["step_index"],
        ),
        default=None,
    )
    return dict(
        **ranks,
        ground_truth_price_gap=gap,
        display_policy=dict(min_pair_ess=policy[0], min_weight_coverage=policy[1]),
        total_personas=len(panel),
        total_panel_weight=float(W),
        step_count=len(steps),
        effective_sample_size=float(W**2 / sum(x * x for x in w.values())),
        failed_calls=sum(e["status"] != "ok" for e in records),
        terminal_completion_share=C,
        overall_abandon_share=A,
        unknown_share=U,
        known_completion_rate=outcomes["known_completion"]["share"],
        completion_bounds=[
            C,
            float(sum(w[p] for p in panel - groups["abandoned"]) / W),
        ],
        outcomes=outcomes,
        execution_status="cancelled" if cancelled else "finished",
        top_dropoff_step=top,
        top_frictions_overall=[list(x) for x in frictions.most_common(6)],
        steps=metrics,
        persona_trajectories=trajectories,
        terminal_mean_perceived_price=metrics[-1]["mean_perceived_price"],
        terminal_price_count=len(quotes[-1]),
    )

"""Simulation effective sample size and paired uncertainty estimation."""

from __future__ import annotations

import math

import numpy as np

from . import storage
from .models import ExperimentInput
from .ssr import measurement_target_for


DEFAULT_LLM_INTRA_CORRELATION = 0.25
MIN_CALIBRATION_PAIRS = 5
PRIOR_SHRINKAGE_PAIRS = 10.0


def kish_effective_sample_size(weights: list[float]) -> float:
    arr = np.asarray(weights, dtype=float)
    arr = arr[np.isfinite(arr) & (arr > 0)]
    if arr.size == 0:
        return 0.0
    return float((arr.sum() ** 2) / np.square(arr).sum())


def equivalent_human_sample_size(
    weights: list[float],
    *,
    intra_model_correlation: float = DEFAULT_LLM_INTRA_CORRELATION,
) -> float:
    """Estimate a simulation design effect under an assumed intra-model correlation.

    Under cluster-correlation design effect D_eff = 1 + (N_kish - 1) * rho, the
    effective independent sample size scales as N_kish / D_eff.
    """
    n_kish = kish_effective_sample_size(weights)
    if n_kish <= 0:
        return 0.0
    rho = max(0.0, min(0.95, float(intra_model_correlation)))
    design_effect = 1.0 + max(0.0, n_kish - 1.0) * rho
    return float(n_kish / design_effect)


OUTCOME_METRICS = {
    "购买意向": "paid_rate",
    "点击阅读意愿": "click_rate",
}
RATE_FIELDS = {
    "paid_rate": ("paid_users", "unique_visitors"),
    "click_rate": ("click_count", "exposure_count"),
}


def calibrate_rho_from_history(
    experiments_with_outcomes: list[tuple[dict, list[dict]]],
    outcome_metric: str | None = "paid_rate",
) -> dict:
    """Use at most one fixed contrast per experiment and keep outcome metrics separate."""
    ai_deltas: list[float] = []
    real_deltas: list[float] = []
    if outcome_metric is not None:
        numerator, denominator = RATE_FIELDS[outcome_metric]
        for experiment, outcomes in experiments_with_outcomes:
            summary = experiment["summary"]
            target = summary.get("measurement_target", "购买意向")
            if OUTCOME_METRICS.get(target) != outcome_metric:
                continue
            variants = sorted(summary["variants"], key=lambda v: v["id"])[:2]
            if len(variants) != 2 or any(v["expected_intent_score"] is None for v in variants):
                continue
            indexed = {out["variant_id"]: out for out in outcomes}
            if any(v["id"] not in indexed for v in variants):
                continue
            a, b = (indexed[v["id"]] for v in variants)
            if any(a.get(key) != b.get(key) for key in ("measurement_start", "measurement_end", "attribution_window")):
                continue
            a_den, b_den = int(a.get(denominator) or 0), int(b.get(denominator) or 0)
            if a_den <= 0 or b_den <= 0:
                continue
            ai_deltas.append(float(variants[0]["expected_intent_score"]) - float(variants[1]["expected_intent_score"]))
            real_deltas.append(int(a[numerator]) / a_den - int(b[numerator]) / b_den)

    pair_count = len(ai_deltas)
    used_experiments = pair_count
    if pair_count < MIN_CALIBRATION_PAIRS:
        return {
            "rho": DEFAULT_LLM_INTRA_CORRELATION,
            "source": "conservative_default",
            "method": "conservative_prior_only",
            "outcome_metric": outcome_metric,
            "min_pairs_required": MIN_CALIBRATION_PAIRS,
            "calibrated_experiments": used_experiments,
            "calibrated_pairs": pair_count,
            "pearson_r": None,
            "explained_variance_r2": None,
            "unexplained_variance_share": None,
            "note": (
                f"符合当前结果口径的独立回流实验有 {pair_count} 项，"
                f"低于 {MIN_CALIBRATION_PAIRS} 项门槛，采用默认假设 ρ={DEFAULT_LLM_INTRA_CORRELATION:.2f}。"
            ),
        }

    x = np.asarray(ai_deltas, dtype=float)
    y = np.asarray(real_deltas, dtype=float)
    if float(np.std(x)) < 1e-12 or float(np.std(y)) < 1e-12:
        return {
            "rho": DEFAULT_LLM_INTRA_CORRELATION,
            "source": "conservative_default",
            "method": "degenerate_zero_variance_fallback",
            "outcome_metric": outcome_metric,
            "min_pairs_required": MIN_CALIBRATION_PAIRS,
            "calibrated_experiments": used_experiments,
            "calibrated_pairs": pair_count,
            "pearson_r": None,
            "explained_variance_r2": None,
            "unexplained_variance_share": None,
            "note": (
                f"历史回流的 {pair_count} 对方案差值方差接近零，无法计算相关系数，"
                f"保持保守先验假设 ρ={DEFAULT_LLM_INTRA_CORRELATION:.2f}。"
            ),
        }

    r = float(np.corrcoef(x, y)[0, 1])
    if not math.isfinite(r):
        r = 0.0
    # Only positive correlation reflects valid predictive alignment; negative r explains 0 variance.
    r2_positive = max(0.0, r) ** 2
    unexplained_share = 1.0 - r2_positive
    rho_bound = max(0.05, min(0.90, unexplained_share))
    weight = pair_count / (pair_count + PRIOR_SHRINKAGE_PAIRS)
    rho_shrunk = weight * rho_bound + (1.0 - weight) * DEFAULT_LLM_INTRA_CORRELATION
    return {
        "rho": round(float(rho_shrunk), 4),
        "source": "exploratory_variance_bound",
        "method": "residual_variance_share_1_minus_r2",
        "outcome_metric": outcome_metric,
        "min_pairs_required": MIN_CALIBRATION_PAIRS,
        "calibrated_experiments": used_experiments,
        "calibrated_pairs": pair_count,
        "pearson_r": round(r, 4),
        "explained_variance_r2": round(r2_positive, 4),
        "unexplained_variance_share": round(unexplained_share, 4),
        "note": (
            f"基于 {used_experiments} 项历史回流实验（{pair_count} 对方案，对比相关 r={r:.3f}、"
            f"未解释残差方差占比 1-R²+={unexplained_share:.3f}），向默认值 0.25 收缩得到探索性相关假设 "
            f"ρ={rho_shrunk:.3f}。聚合结果无法识别个体级相关性。"
        ),
    }


def estimate_empirical_rho_from_storage(outcome_metric: str | None = "paid_rate") -> dict:
    """Match saved simulation contrasts to the requested outcome metric."""
    pairs: list[tuple[dict, list[dict]]] = []
    if outcome_metric is not None:
        for item in storage.list_experiments():
            outcomes = storage.get_outcomes(item["id"])
            if len(outcomes) >= 2:
                experiment = storage.get(item["id"])
                if experiment is not None:
                    pairs.append((experiment, outcomes))
    return calibrate_rho_from_history(pairs, outcome_metric)


def _record_expected_score(ssr: dict) -> float:
    if "expected_intent_score" in ssr and ssr["expected_intent_score"] is not None:
        return float(ssr["expected_intent_score"])
    dist = ssr.get("intent_distribution") or []
    return float(sum((i + 1) * float(v) for i, v in enumerate(dist)))


def estimate_panel_uncertainty(
    records: list[dict],
    experiment: ExperimentInput,
    *,
    intra_model_correlation: float | None = None,
    rho_calibration: dict | None = None,
) -> dict:
    """Compute conditional paired SE, MDE, Kish ESS, and design-effect ESS."""
    if intra_model_correlation is None:
        outcome_metric = OUTCOME_METRICS.get(measurement_target_for(experiment.anchor_version))
        cal = rho_calibration if rho_calibration is not None else estimate_empirical_rho_from_storage(outcome_metric)
        rho_value = float(cal["rho"])
        rho_source = str(cal["source"])
        calibrated_pairs = int(cal.get("calibrated_pairs", 0))
    else:
        rho_value = float(intra_model_correlation)
        rho_source = "manual_override"
        calibrated_pairs = 0

    valid = {
        (r["persona_id"], r["variant_id"]): r
        for r in records
        if r.get("status") == "ok" and isinstance(r.get("ssr"), dict)
    }
    paired = [p for p in experiment.personas if all((p.id, v.id) in valid for v in experiment.variants)]
    weights = [p.weight for p in paired]
    n_paired = len(paired)
    n_kish = kish_effective_sample_size(weights)
    n_human_eq = equivalent_human_sample_size(weights, intra_model_correlation=rho_value)

    if n_paired == 0 or len(experiment.variants) < 2:
        return {
            "interpretation_version": 1,
            "paired_persona_count": n_paired,
            "kish_effective_sample_size": round(n_kish, 2),
            "equivalent_human_sample_size": round(n_human_eq, 2),
            "assumed_intra_model_correlation": round(rho_value, 4),
            "rho_source": rho_source,
            "rho_calibrated_pairs": calibrated_pairs,
            "top_pair": None,
            "paired_delta": None,
            "paired_se": None,
            "ci95_low": None,
            "ci95_high": None,
            "mde_80_power": None,
            "confidence_level": "insufficient_sample",
            "verdict_text": "当前缺少完整配对样本，暂无法区分方案。",
        }

    w = np.asarray(weights, dtype=float)
    w_norm = w / w.sum()
    variant_means = []
    for v in experiment.variants:
        scores = np.asarray([_record_expected_score(valid[(p.id, v.id)]["ssr"]) for p in paired], dtype=float)
        variant_means.append((v.id, v.name, float(np.sum(w_norm * scores)), scores))
    variant_means.sort(key=lambda item: item[2], reverse=True)

    best_id, best_name, best_mean, best_scores = variant_means[0]
    runner_id, runner_name, runner_mean, runner_scores = variant_means[1]
    diffs = best_scores - runner_scores
    delta = float(np.sum(w_norm * diffs))

    if n_paired >= 2 and n_kish > 1.0:
        centered = diffs - delta
        var_num = float(np.sum(w_norm * np.square(centered)))
        denom = max(1e-9, 1.0 - float(np.sum(np.square(w_norm))))
        weighted_var = var_num / denom
        se = math.sqrt(max(0.0, weighted_var / n_kish))
        ci_half = 1.96 * se
        mde = 2.8 * se
    else:
        se = None
        ci_half = None
        mde = None

    if n_paired < 3 or se is None:
        confidence = "insufficient_sample"
        verdict = f"当前仅有 {n_paired} 个完整配对画像，暂无法区分方案。"
    elif se > 0 and delta >= 1.96 * se and delta >= 0.15:
        confidence = "high_separation"
        verdict = f"方案 {best_id} 的模拟意向高出方案 {runner_id} {delta:.3f} 分，可作为下一轮测试的候选。"
    else:
        confidence = "moderate_signal" if se > 0 and delta >= se and delta >= 0.08 else "noisy_indeterminate"
        verdict = f"模拟分差为 {delta:.3f} 分，暂无法区分方案。"

    return {
        "interpretation_version": 1,
        "paired_persona_count": n_paired,
        "kish_effective_sample_size": round(n_kish, 2),
        "equivalent_human_sample_size": round(n_human_eq, 2),
        "assumed_intra_model_correlation": round(rho_value, 4),
        "rho_source": rho_source,
        "rho_calibrated_pairs": calibrated_pairs,
        "top_pair": {"leader_id": best_id, "leader_name": best_name, "runner_up_id": runner_id, "runner_up_name": runner_name},
        "paired_delta": round(delta, 4),
        "paired_se": round(se, 4) if se is not None else None,
        "ci95_low": round(delta - ci_half, 4) if ci_half is not None else None,
        "ci95_high": round(delta + ci_half, 4) if ci_half is not None else None,
        "mde_80_power": round(mde, 4) if mde is not None else None,
        "confidence_level": confidence,
        "verdict_text": verdict,
    }


def sequential_win_confidence_sequence(
    paired_deltas: list[float],
    weights: list[float] | None = None,
    *,
    alpha: float = 0.05,
    min_delta: float = 0.15,
    min_samples: int = 8,
    rho_mix: float = 0.75,
    variance_floor: float = 0.04,
) -> dict:
    """Compute an anytime-valid asymptotic confidence sequence (Waudby-Smith et al. / normal-mixture CS).

    Suitable for sequential early stopping after each paired persona batch without inflating
    Type-I error under optional stopping.

    Parameters
    ----------
    paired_deltas:
        Signed paired differences (e.g. score_A - score_B or pairwise win indicator in {-1, 0, +1}).
    weights:
        Optional positive persona weights; Kish effective sample size replaces raw N when non-uniform.
    alpha:
        Two-sided miscoverage level (default 0.05 for 95% anytime-valid CS).
    min_delta:
        Minimum practical effect threshold. Stopping for winner requires |CS| strictly beyond
        min_delta (or strictly > 0 with lower bound > min_delta); futility stopping requires
        the entire CS to fall inside [-min_delta, +min_delta].
    min_samples:
        Minimum paired observations before early stopping is allowed.
    """
    arr = np.asarray(paired_deltas, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n == 0:
        return {
            "n": 0,
            "n_eff": 0.0,
            "mean_delta": None,
            "std_delta": None,
            "cs_radius": None,
            "cs_low": None,
            "cs_high": None,
            "alpha": alpha,
            "min_delta": min_delta,
            "decision": "continue",
            "should_stop": False,
            "convergence_tier": "insufficient_sample",
            "reason": "尚无已完成配对样本。",
        }

    if weights is not None and len(weights) == len(paired_deltas):
        w_raw = np.asarray(weights, dtype=float)
        mask = np.isfinite(np.asarray(paired_deltas, dtype=float)) & np.isfinite(w_raw) & (w_raw > 0)
        arr = np.asarray(paired_deltas, dtype=float)[mask]
        w_raw = w_raw[mask]
        n = int(arr.size)
        if n == 0:
            return sequential_win_confidence_sequence([], None, alpha=alpha, min_delta=min_delta, min_samples=min_samples)
        w_norm = w_raw / w_raw.sum()
        n_eff = kish_effective_sample_size(w_raw.tolist())
    else:
        w_norm = np.full(n, 1.0 / n, dtype=float)
        n_eff = float(n)

    mean_delta = float(np.sum(w_norm * arr))
    if n >= 2 and n_eff > 1.0:
        denom = max(1e-9, 1.0 - float(np.sum(np.square(w_norm))))
        emp_var = float(np.sum(w_norm * np.square(arr - mean_delta))) / denom
    else:
        emp_var = variance_floor

    # Apply conservative variance floor so identical early responses do not trigger premature stopping.
    eff_var = max(float(emp_var), float(variance_floor))
    rho2 = max(1e-4, float(rho_mix) ** 2)
    t = max(1.0, float(n_eff))
    # Normal-mixture anytime-valid CS boundary (Howard et al. / Waudby-Smith et al. time-uniform CLT)
    inside_log = math.sqrt(t * rho2 + 1.0) / max(1e-9, float(alpha))
    radius = math.sqrt(max(0.0, eff_var * (t * rho2 + 1.0) / (t * t * rho2) * 2.0 * math.log(max(1.0001, inside_log))))
    cs_low = mean_delta - radius
    cs_high = mean_delta + radius

    decision = "continue"
    should_stop = False
    convergence_tier = "in_progress"
    reason = f"已完成 {n} 名配对画像（有效样本 {n_eff:.1f}），95% 置信序列 [{cs_low:.3f}, {cs_high:.3f}] 尚未达到早停阈值。"

    if n >= min_samples and n_eff >= max(2.0, min_samples * 0.5):
        if cs_low > min_delta or cs_high < -min_delta:
            decision = "stop_winner"
            should_stop = True
            convergence_tier = "fast_high_confidence"
            winner_sign = "方案 A 领先" if mean_delta > 0 else "方案 B 领先"
            reason = (
                f"渐近置信序列早停触发（{winner_sign}）：{n} 名配对画像的 {(1 - alpha) * 100:.0f}% "
                f"随时有效置信序列 [{cs_low:.3f}, {cs_high:.3f}] 严格跨越最小有效阈值 ±{min_delta:.3f}。"
            )
        elif min_delta > 0 and cs_low >= -min_delta and cs_high <= min_delta:
            decision = "stop_futility"
            should_stop = True
            convergence_tier = "futility_equivalent"
            reason = (
                f"无差异等效早停触发：{n} 名配对画像的 {(1 - alpha) * 100:.0f}% "
                f"置信序列 [{cs_low:.3f}, {cs_high:.3f}] 整体落入等效窄带 [-{min_delta:.3f}, +{min_delta:.3f}]。"
            )
        else:
            convergence_tier = "running_full_panel"

    return {
        "n": n,
        "n_eff": round(n_eff, 2),
        "mean_delta": round(mean_delta, 4),
        "std_delta": round(math.sqrt(max(0.0, emp_var)), 4),
        "cs_radius": round(radius, 4),
        "cs_low": round(cs_low, 4),
        "cs_high": round(cs_high, 4),
        "alpha": alpha,
        "min_delta": min_delta,
        "decision": decision,
        "should_stop": should_stop,
        "convergence_tier": convergence_tier,
        "reason": reason,
    }

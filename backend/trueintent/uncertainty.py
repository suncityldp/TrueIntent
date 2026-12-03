"""Effective human sample size (ESS), empirical rho calibration, and paired uncertainty estimation."""

from __future__ import annotations

import math

import numpy as np

from . import storage
from .models import ExperimentInput


DEFAULT_LLM_INTRA_CORRELATION = 0.25
PRIOR_PSEUDO_PAIRS = 6.0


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
    """Estimate equivalent independent human sample size under correlated LLM bias.

    Inspired by UQ-LLM-Survey variance-inflation bounds: even if N_kish personas are
    sampled, shared model bias introduces intra-cluster correlation rho_llm so the
    effective independent human sample size scales as N_kish / (1 + (N_kish - 1) * rho).
    """
    n_kish = kish_effective_sample_size(weights)
    if n_kish <= 0:
        return 0.0
    rho = max(0.0, min(0.95, float(intra_model_correlation)))
    design_effect = 1.0 + max(0.0, n_kish - 1.0) * rho
    return float(n_kish / design_effect)


def calibrate_rho_from_history(experiments_with_outcomes: list[tuple[dict, list[dict]]]) -> dict:
    """Dynamically calibrate LLM intra-model correlation rho from historical reconciled outcomes.

    Uses Bayesian shrinkage toward the conservative default (0.25) so small sample counts
    remain conservative while accumulating reconciled pairs shifts rho toward empirical reliability.
    """
    agreements: list[float] = []
    used_experiments = 0

    for experiment, outcomes in experiments_with_outcomes:
        if not outcomes:
            continue
        ai_scores = {
            v["id"]: float(v["expected_intent_score"])
            for v in experiment.get("summary", {}).get("variants", [])
            if v.get("expected_intent_score") is not None
        }
        real_rates: dict[str, float] = {}
        for out in outcomes:
            vid = out.get("variant_id")
            if vid not in ai_scores:
                continue
            visitors = int(out.get("unique_visitors") or 0)
            exposures = int(out.get("exposure_count") or 0)
            if visitors > 0:
                real_rates[vid] = int(out.get("paid_users") or 0) / visitors
            elif exposures > 0:
                real_rates[vid] = int(out.get("click_count") or 0) / exposures
        common = sorted(real_rates)
        if len(common) < 2:
            continue
        exp_pairs = 0
        for i in range(len(common)):
            for j in range(i + 1, len(common)):
                a_id, b_id = common[i], common[j]
                d_ai = ai_scores[a_id] - ai_scores[b_id]
                d_real = real_rates[a_id] - real_rates[b_id]
                if abs(d_ai) < 1e-9 or abs(d_real) < 1e-9:
                    agreements.append(0.5)
                elif (d_ai > 0 and d_real > 0) or (d_ai < 0 and d_real < 0):
                    agreements.append(1.0)
                else:
                    agreements.append(0.0)
                exp_pairs += 1
        if exp_pairs > 0:
            used_experiments += 1

    pair_count = len(agreements)
    if pair_count == 0:
        return {
            "rho": DEFAULT_LLM_INTRA_CORRELATION,
            "source": "conservative_default",
            "calibrated_experiments": 0,
            "calibrated_pairs": 0,
            "mean_directional_agreement": None,
            "note": "尚无已回流真实结果的对照实验，采用保守先验模型相关性 ρ=0.25。",
        }

    mean_agreement = float(np.mean(agreements))
    # Higher empirical directional agreement lowers effective shared-bias rho; low agreement raises it.
    rho_raw = max(0.08, min(0.75, 0.75 - 0.67 * mean_agreement))
    weight = pair_count / (pair_count + PRIOR_PSEUDO_PAIRS)
    rho_shrunk = weight * rho_raw + (1.0 - weight) * DEFAULT_LLM_INTRA_CORRELATION
    return {
        "rho": round(float(rho_shrunk), 4),
        "source": "empirical_reconciled",
        "calibrated_experiments": used_experiments,
        "calibrated_pairs": pair_count,
        "mean_directional_agreement": round(mean_agreement, 4),
        "note": (
            f"已基于 {used_experiments} 项历史真实回流实验（{pair_count} 对方案，方向一致率 "
            f"{mean_agreement * 100:.1f}%）经贝叶斯收缩动态标定 ρ={rho_shrunk:.3f}。"
        ),
    }


def estimate_empirical_rho_from_storage() -> dict:
    """Inspect local SQLite experiments + outcomes to dynamically calibrate rho when available."""
    try:
        items = storage.list_experiments()
        pairs: list[tuple[dict, list[dict]]] = []
        for item in items:
            outcomes = storage.get_outcomes(item["id"])
            if len(outcomes) >= 2:
                exp = storage.get(item["id"])
                if exp is not None:
                    pairs.append((exp, outcomes))
        return calibrate_rho_from_history(pairs)
    except Exception:
        return {
            "rho": DEFAULT_LLM_INTRA_CORRELATION,
            "source": "conservative_default",
            "calibrated_experiments": 0,
            "calibrated_pairs": 0,
            "mean_directional_agreement": None,
            "note": "采用保守先验模型相关性 ρ=0.25。",
        }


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
    """Compute paired SE, MDE, Kish ESS, and equivalent human sample size for a run."""
    if intra_model_correlation is None:
        cal = rho_calibration if rho_calibration is not None else estimate_empirical_rho_from_storage()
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
    rho_tag = f"历史回流标定 ρ={rho_value:.2f}" if rho_source == "empirical_reconciled" else f"保守模型相关性 ρ={rho_value:.2f}"

    if n_paired == 0 or len(experiment.variants) < 2:
        return {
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
            "verdict_text": "当前缺少完整配对样本，无法评估统计不确定性与等效真人样本量。",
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
        verdict = (
            f"当前仅 {n_paired} 个配对 AI 样本（{rho_tag}，约等效于 {n_human_eq:.1f} 位独立真人），"
            "样本量过小，仅适合作为定性挑刺参考，不可据此判断方案胜负。"
        )
    elif se == 0.0 and abs(delta) > 0:
        confidence = "high_separation"
        verdict = (
            f"当前 {n_paired} 个 AI 样本（{rho_tag}，信息量约等效于 {n_human_eq:.1f} 位独立真人）；"
            f"领先差值 Δ=+{delta:.3f}（所有配对样本方向一致），适合初筛放行。"
        )
    elif abs(delta) >= 1.96 * se and abs(delta) >= 0.15:
        confidence = "high_separation"
        verdict = (
            f"当前 {n_paired} 个 AI 样本（{rho_tag}，信息量约等效于 {n_human_eq:.1f} 位独立真人）；"
            f"方案 {best_id} 领先方案 {runner_id} Δ=+{delta:.3f}（配对 SE={se:.3f}，95% 区间 [{delta - ci_half:.3f}, {delta + ci_half:.3f}]），"
            f"信号清晰，但低于 {mde:.2f} 分的微弱差异仍不建议直接拍板。"
        )
    elif abs(delta) >= se and abs(delta) >= 0.08:
        confidence = "moderate_signal"
        verdict = (
            f"当前 {n_paired} 个 AI 样本（{rho_tag}，信息量约等效于 {n_human_eq:.1f} 位独立真人）；"
            f"方案 {best_id} 略领先方案 {runner_id} Δ=+{delta:.3f}（配对 SE={se:.3f}，最小可检差值约 {mde:.2f} 分），"
            "属于中等偏弱信号，建议扩大面板或追问犹豫人群后再决策。"
        )
    else:
        confidence = "noisy_indeterminate"
        verdict = (
            f"当前 {n_paired} 个 AI 样本（{rho_tag}，信息量约等效于 {n_human_eq:.1f} 位独立真人）；"
            f"方案 {best_id} 与方案 {runner_id} 差距仅 Δ=+{delta:.3f}（配对 SE={se:.3f}，最小可检差值约 {mde:.2f} 分），"
            "落入模拟噪声区间，当前结果视为无显著胜负。"
        )

    return {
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

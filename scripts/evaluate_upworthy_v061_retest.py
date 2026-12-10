"""Step 4: Independent deterministic statistical evaluation for Part A
(100-pair stratified Upworthy Confirmatory blind retest) + Grouped OOF AI-feature check.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from trueintent.aggregate_evaluation import evaluate as evaluate_aggregate
from trueintent.business_data import aggregate_labels_csv, prediction_row_id
from trueintent.business_features import parse_feature_batch
from trueintent.business_training import train as train_business
from trueintent.creative import fit_text_baseline, prepare_pairs
from trueintent.runner import _exact_two_sided_binomial_p

ROOT = Path(__file__).resolve().parents[1]
EXPLORATORY_PATH = ROOT / "data" / "upworthy" / "exploratory.csv"
CONFIRMATORY_PATH = ROOT / "data" / "upworthy" / "confirmatory.csv"
PROTOCOL_PATH = ROOT / "reports" / "upworthy-v061-confirmatory-retest-protocol.json"
INPUTS_PATH = ROOT / "data" / "upworthy" / "confirmatory-agent-retest-inputs.json"
CALLS_PATH = ROOT / "data" / "upworthy" / "confirmatory-agent-retest-calls.jsonl"
OUT_PATH = ROOT / "reports" / "upworthy-v061-confirmatory-retest.json"


def _norm_cdf(x: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.vectorize(math.erf)(x / math.sqrt(2.0)))


def _bootstrap_ci(values: np.ndarray, weights: np.ndarray | None = None, *, n_boot: int = 2000, seed: int = 42) -> list[float]:
    if len(values) == 0:
        return [float("nan"), float("nan")]
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(values), size=(n_boot, len(values)))
    if weights is None:
        stats = values[idx].mean(axis=1)
    else:
        w = weights[idx]
        stats = (values[idx] * w).sum(axis=1) / np.maximum(1e-12, w.sum(axis=1))
    lo, hi = np.quantile(stats, [0.025, 0.975])
    return [float(lo), float(hi)]


def _eb_oracle_ceiling(ra: np.ndarray, rb: np.ndarray, se: np.ndarray, tau2: float) -> tuple[np.ndarray, np.ndarray]:
    delta = ra - rb
    z = np.where(se > 0, np.abs(delta) / se, 0.0)
    w = tau2 / (tau2 + se**2)
    p_oracle = _norm_cdf(np.sqrt(w) * z)
    regret_oracle = np.abs(delta) * (1.0 - p_oracle)
    return p_oracle, regret_oracle


def _binomial_retest_ceiling(
    na: np.ndarray,
    ra: np.ndarray,
    nb: np.ndarray,
    rb: np.ndarray,
    *,
    n_rep: int = 2000,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    ca_sim = rng.binomial(na[:, None], ra[:, None], size=(len(na), n_rep))
    cb_sim = rng.binomial(nb[:, None], rb[:, None], size=(len(nb), n_rep))
    sim_delta = ca_sim / na[:, None] - cb_sim / nb[:, None]
    obs_delta = (ra - rb)[:, None]
    sim_tie = sim_delta == 0
    same_sign = (sim_delta * obs_delta) > 0
    agree = np.where(sim_tie, 0.5, same_sign.astype(float))
    choose_a = np.where(sim_tie, 0.5, (sim_delta > 0).astype(float))
    best = np.maximum(ra, rb)[:, None]
    rep_regret = best - (choose_a * ra[:, None] + (1.0 - choose_a) * rb[:, None])
    return agree.mean(axis=1), rep_regret.mean(axis=1)


def _pair_vectors(
    choices: np.ndarray,  # 1.0 = A, 0.0 = B, 0.5 = tie
    ra: np.ndarray,
    rb: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (acc_vec_all, non_tie_mask, regret_pp_vec)."""
    delta = ra - rb
    non_tie = delta != 0
    obs_a = (delta > 0).astype(float)
    # accuracy on pair i: 1 if matches obs winner, 0 if opposite, 0.5 if predicted tie
    acc_vec = np.where(choices == 0.5, 0.5, (choices == obs_a).astype(float))
    chosen_rate = choices * ra + (1.0 - choices) * rb
    regret_pp = 100.0 * (np.maximum(ra, rb) - chosen_rate)
    return acc_vec, non_tie, regret_pp


def _summarize_arm(
    choices: np.ndarray,
    ra: np.ndarray,
    rb: np.ndarray,
    na: np.ndarray,
    nb: np.ndarray,
    mask: np.ndarray,
    *,
    weights: np.ndarray | None = None,
) -> dict:
    acc_vec, non_tie, reg_pp = _pair_vectors(choices, ra, rb)
    m_nt = mask & non_tie
    w_all = weights[mask] if weights is not None else None
    w_nt = weights[m_nt] if weights is not None else None

    if m_nt.any():
        acc = float(np.average(acc_vec[m_nt], weights=w_nt)) if w_nt is not None else float(acc_vec[m_nt].mean())
        acc_ci = _bootstrap_ci(acc_vec[m_nt], w_nt)
    else:
        acc = None
        acc_ci = [None, None]

    macro_reg = float(np.average(reg_pp[mask], weights=w_all)) if w_all is not None else float(reg_pp[mask].mean())
    reg_ci = _bootstrap_ci(reg_pp[mask], w_all)
    traffic_w = (na + nb)[mask].astype(float)
    if w_all is not None:
        traffic_w = traffic_w * w_all
    w_reg = float(np.average(reg_pp[mask], weights=traffic_w))

    tie_rate = float(np.average((choices[mask] == 0.5).astype(float), weights=w_all)) if w_all is not None else float((choices[mask] == 0.5).mean())
    return {
        "n_pairs": int(mask.sum()),
        "n_non_tie": int(m_nt.sum()),
        "tie_or_neither_rate": round(tie_rate, 6),
        "observed_pair_accuracy": round(acc, 6) if acc is not None else None,
        "accuracy_95pct_ci": [round(x, 6) for x in acc_ci] if acc_ci[0] is not None else None,
        "macro_observed_regret_pp": round(macro_reg, 6),
        "regret_pp_95pct_ci": [round(x, 6) for x in reg_ci],
        "traffic_weighted_regret_pp": round(w_reg, 6),
    }


def _head_to_head(
    name_a: str,
    choices_a: np.ndarray,
    name_b: str,
    choices_b: np.ndarray,
    ra: np.ndarray,
    rb: np.ndarray,
    mask: np.ndarray,
) -> dict:
    acc_a, nt, reg_a = _pair_vectors(choices_a, ra, rb)
    acc_b, _, reg_b = _pair_vectors(choices_b, ra, rb)
    m_nt = mask & nt
    acc_diff = (acc_a - acc_b)[m_nt]
    reg_gain = (reg_b - reg_a)[mask]  # positive = arm A lowers regret vs arm B
    acc_ci = _bootstrap_ci(acc_diff)
    reg_ci = _bootstrap_ci(reg_gain)
    return {
        "comparison": f"{name_a} vs {name_b}",
        "n_pairs": int(mask.sum()),
        "n_non_tie": int(m_nt.sum()),
        "accuracy_diff": round(float(acc_diff.mean()), 6),
        "accuracy_diff_95pct_ci": [round(x, 6) for x in acc_ci],
        "accuracy_diff_crosses_zero": bool(acc_ci[0] <= 0.0 <= acc_ci[1]),
        "regret_reduction_pp": round(float(reg_gain.mean()), 6),
        "regret_reduction_95pct_ci_pp": [round(x, 6) for x in reg_ci],
        "regret_reduction_crosses_zero": bool(reg_ci[0] <= 0.0 <= reg_ci[1]),
    }


def _to_business_rows(gt_rows: list[dict], *, available_before_days: int = 1) -> list[dict]:
    rows: list[dict] = []
    base = date(2025, 1, 1)
    for idx, pair in enumerate(gt_rows):
        start = base + timedelta(days=idx % 240)
        exp_id = str(pair["test_id"])
        sku_id = str(pair["eyecatcher_id"])
        for vid, h_col, imp_col, clk_col in (
            ("A", "headline_a", "impressions_a", "clicks_a"),
            ("B", "headline_b", "impressions_b", "clicks_b"),
        ):
            headline = str(pair[h_col])
            imp = int(pair[imp_col])
            clk = int(pair[clk_col])
            rows.append({
                "campaign_id": exp_id,
                "experiment_id": exp_id,
                "variant_id": vid,
                "sku_id": sku_id,
                "brand": "upworthy",
                "category": "editorial_headline",
                "product_title": headline[:80],
                "product_description": headline,
                "marketing_copy": headline,
                "list_price": None,
                "final_price": float(len(headline.split())),
                "promotion_rules": "question" if "?" in headline else "statement",
                "service_benefits": "has_number" if any(ch.isdigit() for ch in headline) else "no_number",
                "competitor_context": "",
                "channel": "upworthy_web",
                "traffic_source": "randomized_ab",
                "material_version": vid,
                "available_at": (start - timedelta(days=available_before_days)).isoformat(),
                "measurement_start": start.isoformat(),
                "measurement_end": (start + timedelta(days=2)).isoformat(),
                "attribution_window": "session_click",
                "measurement_unit": "impression",
                "assignment_unit": "impression",
                "audience_id": "general_readers",
                "segment_id": "",
                "exposure_count": imp,
                "click_count": clk,
                "unique_visitors": imp,
                "paid_users": clk,
                "assigned_users": imp,
                "data_source": "upworthy_confirmatory_archive",
                "treatment_assignment": "control" if vid == "A" else "treatment",
            })
    return rows


def _build_ai_feature_batch(
    biz_rows: list[dict],
    source_sha: str,
    *,
    family: str,
    version: str,
    model_id: str,
    val_by_pair_arm: dict[tuple[str, str], float],
) -> dict:
    col = "direct_intent_score" if family == "direct" else "llm_score"
    buf = io.StringIO(newline="")
    fields = ["id", "source_sha256", "feature_family", "feature_version", "model_id", "feature_available_at", col]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for r in biz_rows:
        m_start = date.fromisoformat(r["measurement_start"])
        avail = datetime(m_start.year, m_start.month, m_start.day, 0, 0, tzinfo=timezone.utc) - timedelta(hours=1)
        writer.writerow({
            "id": prediction_row_id(r),
            "source_sha256": source_sha,
            "feature_family": family,
            "feature_version": version,
            "model_id": model_id,
            "feature_available_at": avail.isoformat(),
            col: f"{val_by_pair_arm[(r['experiment_id'], r['variant_id'])]:.6f}",
        })
    return parse_feature_batch(buf.getvalue().encode("utf-8"), source_sha, biz_rows)


def run_evaluation() -> dict:
    protocol = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))
    inputs = json.loads(INPUTS_PATH.read_text(encoding="utf-8"))
    assert protocol["protocol_version"] == inputs["protocol_version"]
    assert protocol["blind_mapping_sha256"] == inputs["blind_mapping_sha256"]

    # Load and validate all 40 batches
    monadic_items: dict[str, dict] = {}
    pairwise_items: dict[str, dict] = {}
    batches_seen: dict[str, dict] = {}
    type_names = set()
    model_tiers = set()
    total_latency = 0.0

    for line in CALLS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("protocol_version") != protocol["protocol_version"]:
            continue
        batches_seen[rec["batch_id"]] = rec
        type_names.add(rec.get("type_name"))
        model_tiers.add(rec.get("model_tier"))
        total_latency += float(rec.get("latency_seconds", 0.0))
        if rec["kind"] == "monadic":
            for it in rec["results"]:
                monadic_items[it["item_id"]] = it
        else:
            for it in rec["results"]:
                pairwise_items[it["item_id"]] = it

    expected_m_ids = set(inputs["private_mapping"]["monadic"].keys())
    expected_p_ids = set(inputs["private_mapping"]["pairwise"].keys())
    if set(monadic_items) != expected_m_ids:
        raise AssertionError(f"Monadic 缺失/多出: missing={expected_m_ids - set(monadic_items)}")
    if set(pairwise_items) != expected_p_ids:
        raise AssertionError(f"Pairwise 缺失/多出: missing={expected_p_ids - set(pairwise_items)}")

    # Unblind back to the 100 test_ids
    monadic_by_pair: dict[str, dict[str, dict]] = defaultdict(dict)
    for item_id, meta in inputs["private_mapping"]["monadic"].items():
        monadic_by_pair[meta["test_id"]][meta["arm"]] = monadic_items[item_id]

    pairwise_by_pair: dict[str, dict[int, dict]] = defaultdict(dict)
    for item_id, meta in inputs["private_mapping"]["pairwise"].items():
        res = dict(pairwise_items[item_id])
        res["_order"] = meta["order"]
        res["_pass"] = meta["pass"]
        pairwise_by_pair[meta["test_id"]][int(meta["pass"])] = res

    gt = inputs["selected_pairs_ground_truth"]
    gt_df = pd.DataFrame(gt)
    n_pairs = len(gt_df)
    assert n_pairs == 100

    na = gt_df["impressions_a"].to_numpy(dtype=int)
    nb = gt_df["impressions_b"].to_numpy(dtype=int)
    ra = gt_df["rate_a"].to_numpy(dtype=float)
    rb = gt_df["rate_b"].to_numpy(dtype=float)
    se = gt_df["se"].to_numpy(dtype=float)
    z_abs = gt_df["z_abs"].to_numpy(dtype=float)
    strata_arr = gt_df["stratum"].to_numpy()

    # Build arm predictions (1.0=A, 0.0=B, 0.5=tie)
    def _pref_to_canon(pref: str, order: str) -> float:
        if pref == "neither":
            return 0.0
        picked_first = pref == "Option 1"
        if order == "ab":
            return 1.0 if picked_first else -1.0
        return -1.0 if picked_first else 1.0

    def _vote_to_choice(vote: float) -> float:
        if vote > 0:
            return 1.0
        if vote < 0:
            return 0.0
        return 0.5

    monadic_likert = []
    monadic_appeal = []
    pw_p1_neither = []
    pw_p1_forced = []
    pw_dual_neither = []
    pw_dual_forced = []
    pw_dual_forced_tb = []
    dual_votes_numeric = []

    # Position bias & swap consistency counters
    raw_pref_opt1 = 0
    raw_pref_opt2 = 0
    raw_pref_neither = 0
    raw_fw_opt1 = 0
    raw_fw_opt2 = 0
    swap_pref_consistent = 0
    swap_pref_flipped = 0
    swap_pref_one_neither = 0
    swap_pref_both_neither = 0
    swap_fw_consistent = 0
    swap_fw_flipped = 0

    for pair in gt:
        tid = pair["test_id"]
        ma = monadic_by_pair[tid]["a"]
        mb = monadic_by_pair[tid]["b"]
        da, db = int(ma["direct_intent_score"]), int(mb["direct_intent_score"])
        aa, ab = int(ma["click_appeal_0_100"]), int(mb["click_appeal_0_100"])
        monadic_likert.append(1.0 if da > db else (0.0 if da < db else 0.5))
        monadic_appeal.append(1.0 if aa > ab else (0.0 if aa < ab else 0.5))

        p1 = pairwise_by_pair[tid][1]
        p2 = pairwise_by_pair[tid][2]
        assert p1["_order"] != p2["_order"]

        for p in (p1, p2):
            if p["preferred_label"] == "Option 1":
                raw_pref_opt1 += 1
            elif p["preferred_label"] == "Option 2":
                raw_pref_opt2 += 1
            else:
                raw_pref_neither += 1
            if p["forced_winner"] == "Option 1":
                raw_fw_opt1 += 1
            else:
                raw_fw_opt2 += 1

        c1_pref = _pref_to_canon(p1["preferred_label"], p1["_order"])
        c2_pref = _pref_to_canon(p2["preferred_label"], p2["_order"])
        c1_fw = _pref_to_canon(p1["forced_winner"], p1["_order"])
        c2_fw = _pref_to_canon(p2["forced_winner"], p2["_order"])

        pw_p1_neither.append(_vote_to_choice(c1_pref))
        pw_p1_forced.append(_vote_to_choice(c1_fw))
        dual_pref_vote = 0.5 * (c1_pref + c2_pref)
        dual_fw_vote = 0.5 * (c1_fw + c2_fw)
        pw_dual_neither.append(_vote_to_choice(dual_pref_vote))
        pw_dual_forced.append(_vote_to_choice(dual_fw_vote))
        dual_votes_numeric.append(dual_pref_vote)

        # Tie-broken forced winner using summed score_opt across both passes
        s1_a = p1["score_opt1"] if p1["_order"] == "ab" else p1["score_opt2"]
        s1_b = p1["score_opt2"] if p1["_order"] == "ab" else p1["score_opt1"]
        s2_a = p2["score_opt1"] if p2["_order"] == "ab" else p2["score_opt2"]
        s2_b = p2["score_opt2"] if p2["_order"] == "ab" else p2["score_opt1"]
        if dual_fw_vote != 0:
            pw_dual_forced_tb.append(_vote_to_choice(dual_fw_vote))
        elif (s1_a + s2_a) != (s1_b + s2_b):
            pw_dual_forced_tb.append(1.0 if (s1_a + s2_a) > (s1_b + s2_b) else 0.0)
        else:
            pw_dual_forced_tb.append(0.5)

        if c1_pref == 0.0 and c2_pref == 0.0:
            swap_pref_both_neither += 1
        elif c1_pref == 0.0 or c2_pref == 0.0:
            swap_pref_one_neither += 1
        elif c1_pref == c2_pref:
            swap_pref_consistent += 1
        else:
            swap_pref_flipped += 1

        if c1_fw == c2_fw:
            swap_fw_consistent += 1
        else:
            swap_fw_flipped += 1

    # Traditional baselines on the exact same 100 pairs
    exp_pairs, _ = prepare_pairs(pd.read_csv(EXPLORATORY_PATH, low_memory=False))
    exp_hl = set(pd.concat([exp_pairs["headline_a"], exp_pairs["headline_b"]]).str.casefold())
    exp_ag = set(exp_pairs["article_group"])

    conf_pairs, _ = prepare_pairs(pd.read_csv(CONFIRMATORY_PATH, low_memory=False))
    conf_clean = (
        conf_pairs[(conf_pairs["impressions_a"] >= 500) & (conf_pairs["impressions_b"] >= 500)]
        .drop_duplicates(subset=["article_group"])
        .reset_index(drop=True)
    )
    conf_clean = conf_clean[
        (~conf_clean["article_group"].isin(exp_ag))
        & (~conf_clean["headline_a"].str.casefold().isin(exp_hl))
        & (~conf_clean["headline_b"].str.casefold().isin(exp_hl))
    ].reset_index(drop=True)

    sel_ag = set(gt_df["article_group"])
    sel_hl = set(pd.concat([gt_df["headline_a"], gt_df["headline_b"]]).str.casefold())
    conf_train = conf_clean[
        (~conf_clean["article_group"].isin(sel_ag))
        & (~conf_clean["headline_a"].str.casefold().isin(sel_hl))
        & (~conf_clean["headline_b"].str.casefold().isin(sel_hl))
    ].reset_index(drop=True)

    tfidf_conf_pred = fit_text_baseline(conf_train)(gt_df).astype(float)
    from trueintent.creative import split_pairs
    exp_train, _ = split_pairs(exp_pairs)
    tfidf_exp_pred = fit_text_baseline(exp_train)(gt_df).astype(float)

    arms: dict[str, np.ndarray] = {
        "shorter_headline": (gt_df["headline_a"].str.len().to_numpy() <= gt_df["headline_b"].str.len().to_numpy()).astype(float),
        "longer_headline": (gt_df["headline_a"].str.len().to_numpy() >= gt_df["headline_b"].str.len().to_numpy()).astype(float),
        "pairwise_tfidf_logistic_confirmatory": tfidf_conf_pred,
        "pairwise_tfidf_logistic_exploratory": tfidf_exp_pred,
        "monadic_likert_1_5": np.asarray(monadic_likert, dtype=float),
        "monadic_score_0_100": np.asarray(monadic_appeal, dtype=float),
        "pairwise_pass1_with_neither": np.asarray(pw_p1_neither, dtype=float),
        "pairwise_pass1_forced": np.asarray(pw_p1_forced, dtype=float),
        "pairwise_dual_counterbalanced_with_neither": np.asarray(pw_dual_neither, dtype=float),
        "pairwise_dual_counterbalanced_forced": np.asarray(pw_dual_forced, dtype=float),
        "pairwise_dual_forced_tiebreak_score": np.asarray(pw_dual_forced_tb, dtype=float),
    }

    # Noise ceilings: EB-deconvolved Oracle (using full 4,073 disjoint pool tau^2 + 100-pair sample tau^2) & Binomial retest
    pool_ra = conf_clean["clicks_a"].to_numpy(dtype=float) / conf_clean["impressions_a"].to_numpy(dtype=float)
    pool_rb = conf_clean["clicks_b"].to_numpy(dtype=float) / conf_clean["impressions_b"].to_numpy(dtype=float)
    pool_se = np.sqrt(
        pool_ra * (1.0 - pool_ra) / conf_clean["impressions_a"].to_numpy(dtype=float)
        + pool_rb * (1.0 - pool_rb) / conf_clean["impressions_b"].to_numpy(dtype=float)
    )
    tau2_pool_4073 = max(1e-12, float(np.var(pool_ra - pool_rb, ddof=1) - np.mean(pool_se**2)))
    tau2_sample_100 = max(1e-12, float(np.var(ra - rb, ddof=1) - np.mean(se**2)))

    eb_acc_pool, eb_reg_pool = _eb_oracle_ceiling(ra, rb, se, tau2_pool_4073)
    eb_acc_samp, eb_reg_samp = _eb_oracle_ceiling(ra, rb, se, tau2_sample_100)
    bin_acc, bin_reg = _binomial_retest_ceiling(na, ra, nb, rb, n_rep=2000, seed=42)

    pop_counts = protocol["population_stratum_counts"]
    samp_counts = protocol["sample_stratum_targets"]
    pop_weights = np.asarray([pop_counts[s] / samp_counts[s] for s in strata_arr], dtype=float)

    strata_defs = [
        ("z_ge_3.0", strata_arr == "z_ge_3", None),
        ("z_1.96_to_3.0", strata_arr == "z_196_3", None),
        ("z_ge_1.96", np.isin(strata_arr, ["z_ge_3", "z_196_3"]), None),
        ("z_1.0_to_1.96", strata_arr == "z_10_196", None),
        ("z_lt_1.0", strata_arr == "z_lt_10", None),
        ("all_100_unweighted", np.ones(n_pairs, dtype=bool), None),
        ("pop_reweighted_4073", np.ones(n_pairs, dtype=bool), pop_weights),
    ]

    non_tie = (ra - rb) != 0
    strata_out = {}
    for s_name, mask, w_vec in strata_defs:
        w_m = w_vec[mask] if w_vec is not None else None
        m_nt = mask & non_tie
        w_nt = w_vec[m_nt] if w_vec is not None else None
        rand_reg = 100.0 * 0.5 * np.abs(ra - rb)
        ceilings = {
            "eb_oracle_pool4073_accuracy": round(float(np.average(eb_acc_pool[m_nt], weights=w_nt)), 6),
            "eb_oracle_pool4073_regret_pp": round(float(100.0 * np.average(eb_reg_pool[mask], weights=w_m)), 6),
            "eb_oracle_sample100_accuracy": round(float(np.average(eb_acc_samp[m_nt], weights=w_nt)), 6),
            "binomial_retest_accuracy": round(float(np.average(bin_acc[m_nt], weights=w_nt)), 6),
            "binomial_retest_regret_pp": round(float(100.0 * np.average(bin_reg[mask], weights=w_m)), 6),
        }
        arm_stats = {
            arm_name: _summarize_arm(arm_vec, ra, rb, na, nb, mask, weights=w_vec)
            for arm_name, arm_vec in arms.items()
        }
        strata_out[s_name] = {
            "n_pairs": int(mask.sum()),
            "random_expected_regret_pp": round(float(np.average(rand_reg[mask], weights=w_m)), 6),
            "noise_ceilings": ceilings,
            "arms": arm_stats,
        }

    # Go/No-Go gate evaluation on z >= 1.96 (70 pairs)
    sig_mask = np.isin(strata_arr, ["z_ge_3", "z_196_3"])
    gate_arms = [
        "pairwise_dual_counterbalanced_with_neither",
        "pairwise_dual_counterbalanced_forced",
        "pairwise_dual_forced_tiebreak_score",
        "pairwise_pass1_forced",
        "monadic_score_0_100",
        "monadic_likert_1_5",
        "pairwise_tfidf_logistic_confirmatory",
    ]
    go_no_go = {}
    for arm_name in gate_arms:
        st = strata_out["z_ge_1.96"]["arms"][arm_name]
        ci_lo = st["accuracy_95pct_ci"][0]
        go_no_go[arm_name] = {
            "accuracy": st["observed_pair_accuracy"],
            "accuracy_95pct_ci": st["accuracy_95pct_ci"],
            "regret_pp": st["macro_observed_regret_pp"],
            "tie_or_neither_rate": st["tie_or_neither_rate"],
            "gate_ci_low_gt_0_50_pass": bool(ci_lo > 0.50),
        }

    # Paired Bootstrap Head-to-Head Tests
    all_mask = np.ones(n_pairs, dtype=bool)
    head_to_head = {
        "z_ge_1.96": [
            _head_to_head("pairwise_dual_with_neither", arms["pairwise_dual_counterbalanced_with_neither"], "monadic_likert_1_5", arms["monadic_likert_1_5"], ra, rb, sig_mask),
            _head_to_head("pairwise_dual_with_neither", arms["pairwise_dual_counterbalanced_with_neither"], "monadic_score_0_100", arms["monadic_score_0_100"], ra, rb, sig_mask),
            _head_to_head("pairwise_dual_forced", arms["pairwise_dual_counterbalanced_forced"], "monadic_likert_1_5", arms["monadic_likert_1_5"], ra, rb, sig_mask),
            _head_to_head("pairwise_dual_forced", arms["pairwise_dual_counterbalanced_forced"], "monadic_score_0_100", arms["monadic_score_0_100"], ra, rb, sig_mask),
            _head_to_head("pairwise_dual_with_neither", arms["pairwise_dual_counterbalanced_with_neither"], "pairwise_pass1_with_neither", arms["pairwise_pass1_with_neither"], ra, rb, sig_mask),
            _head_to_head("pairwise_dual_forced", arms["pairwise_dual_counterbalanced_forced"], "pairwise_pass1_forced", arms["pairwise_pass1_forced"], ra, rb, sig_mask),
            _head_to_head("pairwise_dual_with_neither", arms["pairwise_dual_counterbalanced_with_neither"], "pairwise_tfidf_confirmatory", arms["pairwise_tfidf_logistic_confirmatory"], ra, rb, sig_mask),
            _head_to_head("pairwise_dual_forced", arms["pairwise_dual_counterbalanced_forced"], "pairwise_tfidf_confirmatory", arms["pairwise_tfidf_logistic_confirmatory"], ra, rb, sig_mask),
        ],
        "all_100": [
            _head_to_head("pairwise_dual_with_neither", arms["pairwise_dual_counterbalanced_with_neither"], "monadic_likert_1_5", arms["monadic_likert_1_5"], ra, rb, all_mask),
            _head_to_head("pairwise_dual_with_neither", arms["pairwise_dual_counterbalanced_with_neither"], "monadic_score_0_100", arms["monadic_score_0_100"], ra, rb, all_mask),
            _head_to_head("pairwise_dual_forced", arms["pairwise_dual_counterbalanced_forced"], "monadic_score_0_100", arms["monadic_score_0_100"], ra, rb, all_mask),
            _head_to_head("pairwise_dual_with_neither", arms["pairwise_dual_counterbalanced_with_neither"], "pairwise_tfidf_confirmatory", arms["pairwise_tfidf_logistic_confirmatory"], ra, rb, all_mask),
            _head_to_head("pairwise_dual_forced", arms["pairwise_dual_counterbalanced_forced"], "pairwise_tfidf_confirmatory", arms["pairwise_tfidf_logistic_confirmatory"], ra, rb, all_mask),
        ],
    }

    # Position bias audit
    decided_pref = raw_pref_opt1 + raw_pref_opt2
    pref_p = _exact_two_sided_binomial_p(raw_pref_opt1, decided_pref) if decided_pref else 1.0
    decided_fw = raw_fw_opt1 + raw_fw_opt2
    fw_p = _exact_two_sided_binomial_p(raw_fw_opt1, decided_fw) if decided_fw else 1.0

    position_bias_audit = {
        "preferred_label_200_calls": {
            "option_1_count": raw_pref_opt1,
            "option_2_count": raw_pref_opt2,
            "neither_count": raw_pref_neither,
            "option_1_share_decided": round(raw_pref_opt1 / decided_pref, 6) if decided_pref else None,
            "binomial_two_sided_p": round(pref_p, 8),
            "position_bias_alert": bool(decided_pref >= 12 and pref_p < 0.05),
            "swap_consistent_pairs": swap_pref_consistent,
            "swap_flipped_pairs": swap_pref_flipped,
            "one_pass_neither_pairs": swap_pref_one_neither,
            "both_pass_neither_pairs": swap_pref_both_neither,
            "swap_consistency_among_both_decided": round(
                swap_pref_consistent / max(1, swap_pref_consistent + swap_pref_flipped), 6
            ),
        },
        "forced_winner_200_calls": {
            "option_1_count": raw_fw_opt1,
            "option_2_count": raw_fw_opt2,
            "option_1_share": round(raw_fw_opt1 / decided_fw, 6) if decided_fw else None,
            "binomial_two_sided_p": round(fw_p, 8),
            "position_bias_alert": bool(decided_fw >= 12 and fw_p < 0.05),
            "swap_consistent_pairs": swap_fw_consistent,
            "swap_flipped_pairs": swap_fw_flipped,
            "swap_consistency_rate": round(swap_fw_consistent / n_pairs, 6),
        },
    }

    # neither & split-pass tie calibration by z-stratum
    calibration_by_stratum = {}
    for s_key in ("z_lt_10", "z_10_196", "z_196_3", "z_ge_3"):
        idxs = [i for i, s in enumerate(strata_arr) if s == s_key]
        both_n = 0
        any_n = 0
        dual_tie = 0
        fw_split = 0
        for i in idxs:
            tid = gt[i]["test_id"]
            p1, p2 = pairwise_by_pair[tid][1], pairwise_by_pair[tid][2]
            n1 = p1["preferred_label"] == "neither"
            n2 = p2["preferred_label"] == "neither"
            if n1 and n2:
                both_n += 1
            if n1 or n2:
                any_n += 1
            if pw_dual_neither[i] == 0.5:
                dual_tie += 1
            if pw_dual_forced[i] == 0.5:
                fw_split += 1
        m_n = len(idxs)
        calibration_by_stratum[s_key] = {
            "n_pairs": m_n,
            "both_passes_neither_rate": round(both_n / m_n, 4),
            "at_least_one_neither_rate": round(any_n / m_n, 4),
            "dual_with_neither_tie_rate": round(dual_tie / m_n, 4),
            "dual_forced_split_rate": round(fw_split / m_n, 4),
        }

    # Grouped OOF AI-Feature Increment Check (25 holdout experiments)
    biz_rows = _to_business_rows(gt)
    source_sha = hashlib.sha256(json.dumps(gt, sort_keys=True).encode("utf-8")).hexdigest()

    val_direct_appeal: dict[tuple[str, str], float] = {}
    val_llm_pairwise: dict[tuple[str, str], float] = {}
    val_llm_appeal: dict[tuple[str, str], float] = {}
    for i, pair in enumerate(gt):
        tid = pair["test_id"]
        ma = monadic_by_pair[tid]["a"]
        mb = monadic_by_pair[tid]["b"]
        val_direct_appeal[(tid, "A")] = 1.0 + 4.0 * float(ma["click_appeal_0_100"]) / 100.0
        val_direct_appeal[(tid, "B")] = 1.0 + 4.0 * float(mb["click_appeal_0_100"]) / 100.0
        val_llm_appeal[(tid, "A")] = float(ma["click_appeal_0_100"]) / 100.0
        val_llm_appeal[(tid, "B")] = float(mb["click_appeal_0_100"]) / 100.0
        dv = dual_votes_numeric[i]
        val_llm_pairwise[(tid, "A")] = (1.0 + dv) / 2.0
        val_llm_pairwise[(tid, "B")] = (1.0 - dv) / 2.0

    direct_batch = _build_ai_feature_batch(
        biz_rows, source_sha, family="direct", version="monadic-appeal-v1", model_id="frontier-agent-pro", val_by_pair_arm=val_direct_appeal
    )
    llm_batch = _build_ai_feature_batch(
        biz_rows, source_sha, family="llm", version="dual-counterbalanced-vote-v1", model_id="frontier-agent-pro", val_by_pair_arm=val_llm_pairwise
    )

    base_meta, _, base_labels, base_preds = train_business(
        biz_rows, source_sha, mode="experiment", test_fraction=0.25, catboost_iterations=60,
        calibration="both", prediction_interval_alpha=0.10, strategy="oof_adaptive", target="paid_rate",
    )
    aug_meta, _, _, aug_preds = train_business(
        biz_rows, source_sha, mode="experiment", test_fraction=0.25, catboost_iterations=60,
        calibration="both", prediction_interval_alpha=0.10, ai_feature_batches={"direct": direct_batch, "llm": llm_batch},
        strategy="oof_adaptive", target="paid_rate",
    )

    def _eval_pred_vs_base(cand_bytes: bytes, ref_bytes: bytes) -> dict:
        ref_rows = {r["id"]: r for r in csv.DictReader(io.StringIO(ref_bytes.decode("utf-8")))}
        merged_lines = ["id,probability,baseline_probability"]
        for r in csv.DictReader(io.StringIO(cand_bytes.decode("utf-8"))):
            merged_lines.append(f"{r['id']},{r['probability']},{ref_rows[r['id']]['probability']}")
        ev = evaluate_aggregate(("\n".join(merged_lines) + "\n").encode("utf-8"), base_labels)
        return {
            "log_loss": round(float(ev["metrics"]["log_loss_per_visitor"]), 7),
            "baseline_log_loss": round(float(ev["baseline_metrics"]["log_loss_per_visitor"]), 7),
            "log_loss_gain": round(float(ev["log_loss_gain_vs_baseline"]), 7),
            "paired_campaign_bootstrap_95pct": [round(float(x), 7) for x in ev.get("paired_campaign_bootstrap_95pct_interval", [])],
        }

    oof_ai_check = {
        "status": "exploratory_25_holdout_experiments",
        "train_experiments": len(base_meta["split"]["train_groups"]),
        "test_experiments": len(base_meta["split"]["test_groups"]),
        "pglm_plus_direct_vs_base_pglm": _eval_pred_vs_base(aug_preds["pairwise_delta_glm_plus_direct_platt"], base_preds["pairwise_delta_glm_platt"]),
        "pglm_plus_llm_vs_base_pglm": _eval_pred_vs_base(aug_preds["pairwise_delta_glm_plus_llm_platt"], base_preds["pairwise_delta_glm_platt"]),
        "logistic_plus_direct_vs_base_logistic": _eval_pred_vs_base(aug_preds["logistic_plus_direct_platt"], base_preds["logistic_platt"]),
        "logistic_plus_llm_vs_base_logistic": _eval_pred_vs_base(aug_preds["logistic_plus_llm_platt"], base_preds["logistic_platt"]),
        "pglm_plus_direct_vs_historical": _eval_pred_vs_base(aug_preds["pairwise_delta_glm_plus_direct_platt"], base_preds["historical"]),
        "pglm_plus_llm_vs_historical": _eval_pred_vs_base(aug_preds["pairwise_delta_glm_plus_llm_platt"], base_preds["historical"]),
    }

    report = {
        "benchmark": "upworthy_v061_confirmatory_decision_validity_retest",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "protocol_version": protocol["protocol_version"],
        "blind_mapping_sha256": protocol["blind_mapping_sha256"],
        "execution_metadata": {
            "batches_completed": len(batches_seen),
            "monadic_items": len(monadic_items),
            "pairwise_judgments": len(pairwise_items),
            "agent_type_names": sorted(str(x) for x in type_names),
            "agent_model_tiers": sorted(str(x) for x in model_tiers),
            "sum_batch_latency_seconds": round(total_latency, 2),
        },
        "eb_deconvolution": {
            "tau2_pool_4073": round(tau2_pool_4073, 10),
            "tau_pp_pool_4073": round(100.0 * math.sqrt(tau2_pool_4073), 5),
            "tau2_sample_100": round(tau2_sample_100, 10),
            "tau_pp_sample_100": round(100.0 * math.sqrt(tau2_sample_100), 5),
        },
        "strata": strata_out,
        "go_no_go_gate_on_z_ge_196": go_no_go,
        "head_to_head_paired_bootstrap": head_to_head,
        "position_bias_audit": position_bias_audit,
        "neither_and_tie_calibration": calibration_by_stratum,
        "grouped_oof_ai_feature_increment": oof_ai_check,
        "scientific_limitations": protocol["scientific_limitations"],
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_evaluation()
    print(json.dumps({
        "execution_metadata": rep["execution_metadata"],
        "go_no_go_gate_on_z_ge_196": rep["go_no_go_gate_on_z_ge_196"],
        "position_bias_audit": rep["position_bias_audit"],
        "neither_and_tie_calibration": rep["neither_and_tie_calibration"],
        "head_to_head_z_ge_196": rep["head_to_head_paired_bootstrap"]["z_ge_1.96"],
        "grouped_oof_ai_feature_increment": rep["grouped_oof_ai_feature_increment"],
    }, ensure_ascii=False, indent=2))

"""Part C: Zero-call stratified re-analysis, noise ceiling, and position-bias audit
on the frozen 439-pair Upworthy LLM holdout (`data/upworthy/llm-holdout-calls.jsonl`).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from trueintent.creative import _metrics, fit_text_baseline, prepare_pairs, split_pairs
from trueintent.runner import _exact_two_sided_binomial_p

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "upworthy" / "exploratory.csv"
PROTOCOL_PATH = ROOT / "reports" / "upworthy-llm-holdout-protocol.json"
HOLDOUT_REPORT_PATH = ROOT / "reports" / "upworthy-llm-holdout.json"
EMBEDDING_REPORT_PATH = ROOT / "reports" / "upworthy-embedding-baseline.json"
CALLS_PATH = ROOT / "data" / "upworthy" / "llm-holdout-calls.jsonl"
OUT_PATH = ROOT / "reports" / "upworthy-part-c-strata-ceiling.json"


def _norm_cdf(x: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.vectorize(math.erf)(x / math.sqrt(2.0)))


def _bootstrap_ci(values: np.ndarray, *, n_boot: int = 2000, seed: int = 42) -> list[float]:
    if len(values) == 0:
        return [float("nan"), float("nan")]
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(values), size=(n_boot, len(values)))
    means = values[idx].mean(axis=1)
    lo, hi = np.quantile(means, [0.025, 0.975])
    return [float(lo), float(hi)]


def _eb_oracle_ceiling(
    ra: np.ndarray, rb: np.ndarray, se: np.ndarray, tau2: float
) -> tuple[np.ndarray, np.ndarray]:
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

    # Agreement on non-tie observed pairs (ties in sim get 0.5)
    same_sign = (sim_delta * obs_delta) > 0
    sim_tie = sim_delta == 0
    agree = np.where(sim_tie, 0.5, same_sign.astype(float))
    # Expected regret if you pick whichever arm wins in a replicate
    choose_a = np.where(sim_tie, 0.5, (sim_delta > 0).astype(float))
    best = np.maximum(ra, rb)[:, None]
    chosen_rate = choose_a * ra[:, None] + (1.0 - choose_a) * rb[:, None]
    rep_regret = best - chosen_rate
    return agree.mean(axis=1), rep_regret.mean(axis=1)


def _position_bias_audit(records: list[dict], selected_ids: set[str]) -> dict:
    filtered = [r for r in records if r["test_id"] in selected_ids]
    out: dict[str, dict] = {}
    for label, subset in (
        ("no_persona", [r for r in filtered if r["condition"] == "no_persona"]),
        ("synthetic_persona", [r for r in filtered if r["condition"] == "synthetic_persona"]),
        ("combined", filtered),
    ):
        first_pos = 0
        second_pos = 0
        invalid = 0
        by_test_order: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"ab": [], "ba": []})
        for r in subset:
            try:
                raw_choice = json.loads(r["answer"])["choice"]
            except (json.JSONDecodeError, KeyError, TypeError):
                invalid += 1
                continue
            if raw_choice == "A":
                first_pos += 1
            elif raw_choice == "B":
                second_pos += 1
            else:
                invalid += 1
            by_test_order[r["test_id"]][r["order"]].append(r["canonical_choice"])

        decided = first_pos + second_pos
        p_val = _exact_two_sided_binomial_p(first_pos, decided) if decided > 0 else 1.0
        # Swap consistency across tests that happened to receive both "ab" and "ba" across the 3 reps
        both_orders = 0
        consistent = 0
        position_locked = 0
        for _, orders in by_test_order.items():
            if orders["ab"] and orders["ba"]:
                both_orders += 1
                # Compare deterministic majority/mode within each order (each test has 3 reps total, so 1+2)
                maj_ab = max(set(orders["ab"]), key=orders["ab"].count)
                maj_ba = max(set(orders["ba"]), key=orders["ba"].count)
                if maj_ab == maj_ba:
                    consistent += 1
                else:
                    position_locked += 1
        out[label] = {
            "total_calls": len(subset),
            "first_position_A_choices": first_pos,
            "second_position_B_choices": second_pos,
            "invalid_choices": invalid,
            "first_position_share": round(first_pos / decided, 6) if decided else None,
            "binomial_two_sided_p": round(p_val, 8),
            "position_bias_alert": bool(decided >= 12 and p_val < 0.05),
            "tests_with_both_ab_and_ba_orders": both_orders,
            "swap_consistent_tests": consistent,
            "swap_flipped_tests": position_locked,
            "swap_consistency_rate": round(consistent / both_orders, 6) if both_orders else None,
        }
    return out


def run_analysis() -> dict:
    protocol = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))
    holdout_ref = json.loads(HOLDOUT_REPORT_PATH.read_text(encoding="utf-8"))

    raw_bytes = SOURCE.read_bytes()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha != protocol["dataset_sha256"]:
        raise AssertionError(f"exploratory.csv SHA-256 不匹配：{actual_sha} != {protocol['dataset_sha256']}")

    pairs, quality = prepare_pairs(pd.read_csv(SOURCE))
    train, holdout = split_pairs(pairs)
    perm = np.random.default_rng(42).permutation(len(holdout))
    selected = holdout.iloc[perm[8 : 8 + 439]].reset_index(drop=True)
    if selected["test_id"].tolist() != holdout_ref["selected_test_ids"]:
        raise AssertionError("重建的 439 组 test_id 顺序与 reports/upworthy-llm-holdout.json 不一致")

    existing: dict[tuple[str, str, int], dict] = {}
    all_records: list[dict] = []
    for line in CALLS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("protocol_version") == protocol["protocol_version"]:
            key = (rec["test_id"], rec["condition"], int(rec["repetition"]))
            existing[key] = rec
            all_records.append(rec)

    selected_id_set = set(selected["test_id"].tolist())
    # Verify completeness for selected 439 pairs
    decisions: dict[str, list[bool]] = {
        "single_no_persona": [],
        "repeated_no_persona": [],
        "synthetic_persona_panel": [],
    }
    for row in selected.itertuples(index=False):
        no_p = [existing[(row.test_id, "no_persona", r)]["canonical_choice"] for r in range(3)]
        syn_p = [existing[(row.test_id, "synthetic_persona", r)]["canonical_choice"] for r in range(3)]
        decisions["single_no_persona"].append(no_p[0] == "a")
        decisions["repeated_no_persona"].append(sum(c == "a" for c in no_p) >= 2)
        decisions["synthetic_persona_panel"].append(sum(c == "a" for c in syn_p) >= 2)

    methods: dict[str, np.ndarray] = {
        "shorter_headline": selected["headline_a"].str.len().to_numpy() <= selected["headline_b"].str.len().to_numpy(),
        "pairwise_tfidf_logistic": fit_text_baseline(train)(selected),
    }

    embedding_report = json.loads(EMBEDDING_REPORT_PATH.read_text(encoding="utf-8"))
    emb_cache_path = ROOT / Path(embedding_report["embedding_cache"])
    if emb_cache_path.exists():
        with np.load(emb_cache_path) as cache:
            cached_headlines = cache["headlines"].tolist()
            cached_vectors = cache["vectors"]
        by_headline = dict(zip(cached_headlines, cached_vectors))

        def _emb_diff(rows: pd.DataFrame) -> np.ndarray:
            return np.stack([by_headline[a] - by_headline[b] for a, b in zip(rows["headline_a"], rows["headline_b"])])

        train_delta = train["clicks_a"] / train["impressions_a"] - train["clicks_b"] / train["impressions_b"]
        non_tie_tr = train_delta != 0
        labels_tr = (train_delta.loc[non_tie_tr] > 0).astype(int)
        x_emb = _emb_diff(train.loc[non_tie_tr])
        emb_clf = LogisticRegression(fit_intercept=False, max_iter=1000)
        emb_clf.fit(np.concatenate([x_emb, -x_emb]), np.r_[labels_tr, 1 - labels_tr])
        methods["pairwise_embedding_logistic"] = emb_clf.predict_proba(_emb_diff(selected))[:, 1] >= 0.5

    for k, v in decisions.items():
        methods[k] = np.asarray(v, dtype=bool)

    # Assert exact parity with saved upworthy-llm-holdout.json on all 439 pairs
    ref_rep = holdout_ref["baselines"]["repeated_no_persona"]
    cur_rep = _metrics(selected, methods["repeated_no_persona"])
    assert abs(cur_rep["observed_pair_accuracy"] - ref_rep["observed_pair_accuracy"]) < 1e-4
    assert abs(cur_rep["macro_observed_regret_percentage_points"] - ref_rep["macro_observed_regret_percentage_points"]) < 1e-4

    na = selected["impressions_a"].to_numpy(dtype=int)
    nb = selected["impressions_b"].to_numpy(dtype=int)
    ra = selected["clicks_a"].to_numpy(dtype=float) / na
    rb = selected["clicks_b"].to_numpy(dtype=float) / nb
    delta = ra - rb
    se = np.sqrt(ra * (1.0 - ra) / na + rb * (1.0 - rb) / nb)
    z = np.where(se > 0, np.abs(delta) / se, 0.0)
    non_tie = delta != 0

    # Prior variance tau^2 via EB deconvolution
    tau2_439 = max(1e-12, float(np.var(delta, ddof=1) - np.mean(se**2)))
    all_ra = pairs["clicks_a"].to_numpy(dtype=float) / pairs["impressions_a"].to_numpy(dtype=float)
    all_rb = pairs["clicks_b"].to_numpy(dtype=float) / pairs["impressions_b"].to_numpy(dtype=float)
    all_se = np.sqrt(
        all_ra * (1.0 - all_ra) / pairs["impressions_a"].to_numpy(dtype=float)
        + all_rb * (1.0 - all_rb) / pairs["impressions_b"].to_numpy(dtype=float)
    )
    tau2_full_1804 = max(1e-12, float(np.var(all_ra - all_rb, ddof=1) - np.mean(all_se**2)))

    eb_acc_439, eb_reg_439 = _eb_oracle_ceiling(ra, rb, se, tau2_439)
    eb_acc_full, eb_reg_full = _eb_oracle_ceiling(ra, rb, se, tau2_full_1804)
    bin_acc, bin_reg = _binomial_retest_ceiling(na, ra, nb, rb, n_rep=2000, seed=42)

    strata_masks = {
        "all": np.ones(len(selected), dtype=bool),
        "z_lt_1.0": z < 1.0,
        "z_1.0_to_1.96": (z >= 1.0) & (z < 1.96),
        "z_ge_1.96": z >= 1.96,
        "z_1.96_to_3.0": (z >= 1.96) & (z < 3.0),
        "z_ge_3.0": z >= 3.0,
    }

    tfidf_choose = methods["pairwise_tfidf_logistic"]
    tfidf_regret_all = np.maximum(ra, rb) - np.where(tfidf_choose, ra, rb)
    random_regret_all = 0.5 * np.abs(delta)

    strata_results = {}
    for s_name, mask in strata_masks.items():
        sub_df = selected.loc[mask].reset_index(drop=True)
        n_sub = int(mask.sum())
        non_tie_mask = mask & non_tie
        n_non_tie = int(non_tie_mask.sum())

        rand_reg_pp = float(100.0 * random_regret_all[mask].mean()) if n_sub else None
        rand_wreg_pp = float(100.0 * np.average(random_regret_all[mask], weights=(na + nb)[mask])) if n_sub else None

        method_stats = {}
        for m_name, choose in methods.items():
            m = _metrics(sub_df, choose[mask])
            hits = (choose[non_tie_mask] == (delta[non_tie_mask] > 0)).astype(float)
            reg_pp_vec = 100.0 * (np.maximum(ra[mask], rb[mask]) - np.where(choose[mask], ra[mask], rb[mask]))
            gain_rand_vec = 100.0 * random_regret_all[mask] - reg_pp_vec
            gain_tfidf_vec = 100.0 * tfidf_regret_all[mask] - reg_pp_vec
            method_stats[m_name] = {
                "observed_pair_accuracy": round(float(m["observed_pair_accuracy"]), 6) if m["observed_pair_accuracy"] is not None else None,
                "accuracy_95pct_ci": [round(x, 6) for x in _bootstrap_ci(hits)],
                "macro_observed_regret_pp": round(float(m["macro_observed_regret_percentage_points"]), 6),
                "regret_pp_95pct_ci": [round(x, 6) for x in _bootstrap_ci(reg_pp_vec)],
                "traffic_weighted_regret_pp": round(float(m["traffic_weighted_observed_regret_percentage_points"]), 6),
                "regret_gain_vs_random_pp": round(float(gain_rand_vec.mean()), 6),
                "regret_gain_vs_random_95pct_ci": [round(x, 6) for x in _bootstrap_ci(gain_rand_vec)],
                "regret_gain_vs_tfidf_pp": round(float(gain_tfidf_vec.mean()), 6),
                "regret_gain_vs_tfidf_95pct_ci": [round(x, 6) for x in _bootstrap_ci(gain_tfidf_vec)],
            }

        strata_results[s_name] = {
            "n_pairs": n_sub,
            "n_non_tie": n_non_tie,
            "random_expected_regret_pp": round(rand_reg_pp, 6) if rand_reg_pp is not None else None,
            "random_traffic_weighted_regret_pp": round(rand_wreg_pp, 6) if rand_wreg_pp is not None else None,
            "noise_ceilings": {
                "eb_oracle_439tau_accuracy": round(float(eb_acc_439[non_tie_mask].mean()), 6) if n_non_tie else None,
                "eb_oracle_439tau_regret_pp": round(float(100.0 * eb_reg_439[mask].mean()), 6),
                "eb_oracle_full1804tau_accuracy": round(float(eb_acc_full[non_tie_mask].mean()), 6) if n_non_tie else None,
                "eb_oracle_full1804tau_regret_pp": round(float(100.0 * eb_reg_full[mask].mean()), 6),
                "binomial_retest_accuracy": round(float(bin_acc[non_tie_mask].mean()), 6) if n_non_tie else None,
                "binomial_retest_regret_pp": round(float(100.0 * bin_reg[mask].mean()), 6),
            },
            "methods": method_stats,
        }

    # Pre-registered gate check on z >= 1.96 (accuracy 95% CI low > 0.50)
    gate_models = [
        "repeated_no_persona",
        "single_no_persona",
        "synthetic_persona_panel",
        "pairwise_tfidf_logistic",
        "pairwise_embedding_logistic",
    ]
    go_no_go_z_ge_196 = {}
    for m_name in gate_models:
        if m_name not in strata_results["z_ge_1.96"]["methods"]:
            continue
        st = strata_results["z_ge_1.96"]["methods"][m_name]
        ci_lo = st["accuracy_95pct_ci"][0]
        go_no_go_z_ge_196[m_name] = {
            "accuracy": st["observed_pair_accuracy"],
            "accuracy_95pct_ci": st["accuracy_95pct_ci"],
            "gate_ci_low_gt_0_50_pass": bool(ci_lo > 0.50),
        }

    report = {
        "analysis": "upworthy_part_c_zero_call_strata_and_noise_ceiling",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_dataset_sha256": actual_sha,
        "evaluated_pairs": len(selected),
        "chat_model": protocol["chat_model"],
        "eb_deconvolution": {
            "tau2_439": round(tau2_439, 10),
            "tau_pp_439": round(100.0 * math.sqrt(tau2_439), 5),
            "mean_se_pp_439": round(100.0 * float(np.sqrt(np.mean(se**2))), 5),
            "tau2_full_1804": round(tau2_full_1804, 10),
            "tau_pp_full_1804": round(100.0 * math.sqrt(tau2_full_1804), 5),
        },
        "strata": strata_results,
        "go_no_go_gate_on_z_ge_196": go_no_go_z_ge_196,
        "position_bias_audit": _position_bias_audit(all_records, selected_id_set),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_analysis()
    print(json.dumps({
        "evaluated_pairs": rep["evaluated_pairs"],
        "eb_deconvolution": rep["eb_deconvolution"],
        "go_no_go_gate_on_z_ge_196": rep["go_no_go_gate_on_z_ge_196"],
        "position_bias_audit": rep["position_bias_audit"],
        "z_ge_196_summary": {
            "n_pairs": rep["strata"]["z_ge_1.96"]["n_pairs"],
            "ceilings": rep["strata"]["z_ge_1.96"]["noise_ceilings"],
            "methods": {k: {"acc": v["observed_pair_accuracy"], "ci": v["accuracy_95pct_ci"], "regret_pp": v["macro_observed_regret_pp"]} for k, v in rep["strata"]["z_ge_1.96"]["methods"].items()},
        },
        "z_ge_3_summary": {
            "n_pairs": rep["strata"]["z_ge_3.0"]["n_pairs"],
            "ceilings": rep["strata"]["z_ge_3.0"]["noise_ceilings"],
            "methods": {k: {"acc": v["observed_pair_accuracy"], "ci": v["accuracy_95pct_ci"], "regret_pp": v["macro_observed_regret_pp"]} for k, v in rep["strata"]["z_ge_3.0"]["methods"].items()},
        },
        "z_lt_1_summary": {
            "n_pairs": rep["strata"]["z_lt_1.0"]["n_pairs"],
            "ceilings": rep["strata"]["z_lt_1.0"]["noise_ceilings"],
            "methods": {k: {"acc": v["observed_pair_accuracy"], "ci": v["accuracy_95pct_ci"]} for k, v in rep["strata"]["z_lt_1.0"]["methods"].items()},
        },
    }, ensure_ascii=False, indent=2))

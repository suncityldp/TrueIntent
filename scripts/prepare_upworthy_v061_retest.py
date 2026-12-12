"""Prepare and freeze the 100-pair stratified Upworthy Confirmatory blind retest (Part A).

Guarantees:
1. All 100 pairs come from `data/upworthy/confirmatory.csv` with impressions >= 500 per arm,
   deduplicated by `article_group`, and strictly disjoint from `exploratory.csv` by both
   `article_group` and casefolded headline text.
2. Stratified sampling: 35 (`z>=3.0`) + 35 (`1.96<=z<3.0`) + 15 (`1.0<=z<1.96`) + 15 (`z<1.0`).
3. Monadic batches never place both headlines of the same A/B pair into the same batch.
4. Counterbalanced pairwise batches run Pass 1 (`P1-001..P1-100`) and exact-swapped Pass 2
   (`P2-001..P2-100`) with zero metadata leakage.
5. Pre-registered protocol and mapping SHA-256 are frozen BEFORE any model call.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from trueintent.creative import prepare_pairs

ROOT = Path(__file__).resolve().parents[1]
EXPLORATORY_PATH = ROOT / "data" / "upworthy" / "exploratory.csv"
CONFIRMATORY_PATH = ROOT / "data" / "upworthy" / "confirmatory.csv"
PROTOCOL_OUT = ROOT / "reports" / "upworthy-v061-confirmatory-retest-protocol.json"
INPUTS_OUT = ROOT / "data" / "upworthy" / "confirmatory-agent-retest-inputs.json"

PROTOCOL_VERSION = "upworthy-v061-confirmatory-agent-retest-v1"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_json(obj: object) -> str:
    encoded = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _sha256_bytes(encoded)


def prepare_pool(exploratory, confirmatory):
    exp_pairs, _ = prepare_pairs(pd.read_csv(exploratory, low_memory=False))
    exp_hl = set(pd.concat([exp_pairs["headline_a"], exp_pairs["headline_b"]]).str.casefold())
    exp_ag = set(exp_pairs["article_group"])

    conf_pairs, conf_quality = prepare_pairs(pd.read_csv(confirmatory, low_memory=False))
    conf_pairs = (
        conf_pairs[(conf_pairs["impressions_a"] >= 500) & (conf_pairs["impressions_b"] >= 500)]
        .drop_duplicates(subset=["article_group"])
        .reset_index(drop=True)
    )
    clean = conf_pairs[
        (~conf_pairs["article_group"].isin(exp_ag))
        & (~conf_pairs["headline_a"].str.casefold().isin(exp_hl))
        & (~conf_pairs["headline_b"].str.casefold().isin(exp_hl))
    ].reset_index(drop=True)

    ra = clean["clicks_a"].to_numpy(dtype=float) / clean["impressions_a"].to_numpy(dtype=float)
    rb = clean["clicks_b"].to_numpy(dtype=float) / clean["impressions_b"].to_numpy(dtype=float)
    se = np.sqrt(
        ra * (1.0 - ra) / clean["impressions_a"].to_numpy(dtype=float)
        + rb * (1.0 - rb) / clean["impressions_b"].to_numpy(dtype=float)
    )
    z = np.where(se > 0, np.abs(ra - rb) / se, 0.0)
    clean = clean.copy()
    clean["rate_a"] = ra
    clean["rate_b"] = rb
    clean["se"] = se
    clean["z_abs"] = z

    def _stratum(zv: float) -> str:
        if zv >= 3.0:
            return "z_ge_3"
        if zv >= 1.96:
            return "z_196_3"
        if zv >= 1.0:
            return "z_10_196"
        return "z_lt_10"

    clean["stratum"] = [ _stratum(float(v)) for v in z ]
    return clean, conf_quality


def prepare_and_freeze() -> tuple[dict, dict]:
    exp_bytes = EXPLORATORY_PATH.read_bytes()
    conf_bytes = CONFIRMATORY_PATH.read_bytes()
    exp_sha = _sha256_bytes(exp_bytes)
    conf_sha = _sha256_bytes(conf_bytes)

    clean, conf_quality = prepare_pool(EXPLORATORY_PATH, CONFIRMATORY_PATH)
    pop_counts = {s: int((clean["stratum"] == s).sum()) for s in ("z_ge_3", "z_196_3", "z_10_196", "z_lt_10")}

    targets = [("z_ge_3", 35), ("z_196_3", 35), ("z_10_196", 15), ("z_lt_10", 15)]
    rng = np.random.default_rng(20261209)
    picked_parts = []
    for s_name, count in targets:
        sub = clean[clean["stratum"] == s_name].sort_values("test_id").reset_index(drop=True)
        if len(sub) < count:
            raise RuntimeError(f"分层 {s_name} 样本不足：{len(sub)} < {count}")
        idx = rng.choice(len(sub), size=count, replace=False)
        picked_parts.append(sub.iloc[sorted(idx)])

    selected = pd.concat(picked_parts, ignore_index=True).sort_values("test_id").reset_index(drop=True)
    assert len(selected) == 100
    assert selected["test_id"].nunique() == 100
    assert selected["article_group"].nunique() == 100
    sig_mask = selected["stratum"].isin(["z_ge_3", "z_196_3"])
    assert int((selected.loc[sig_mask, "rate_a"] == selected.loc[sig_mask, "rate_b"]).sum()) == 0

    # Build Monadic blind batches (20 batches x 10 items = 200 headlines; never same pair in one batch)
    rng_mon = np.random.default_rng(2026120901)
    half_1_items = []
    half_2_items = []
    for row in selected.itertuples(index=False):
        a_in_h1 = bool(rng_mon.integers(0, 2) == 0)
        if a_in_h1:
            half_1_items.append({"test_id": row.test_id, "arm": "a", "headline": row.headline_a})
            half_2_items.append({"test_id": row.test_id, "arm": "b", "headline": row.headline_b})
        else:
            half_1_items.append({"test_id": row.test_id, "arm": "b", "headline": row.headline_b})
            half_2_items.append({"test_id": row.test_id, "arm": "a", "headline": row.headline_a})

    perm_h1 = rng_mon.permutation(len(half_1_items))
    perm_h2 = rng_mon.permutation(len(half_2_items))
    half_1_shuf = [half_1_items[i] for i in perm_h1]
    half_2_shuf = [half_2_items[i] for i in perm_h2]

    monadic_batches: list[dict] = []
    monadic_mapping: dict[str, dict] = {}
    for half_tag, items_list, prefix, batch_offset in (
        ("half_1", half_1_shuf, "M1", 1),
        ("half_2", half_2_shuf, "M2", 11),
    ):
        for b_idx in range(10):
            batch_id = f"monadic_{batch_offset + b_idx:02d}"
            chunk = items_list[b_idx * 10 : (b_idx + 1) * 10]
            blind_items = []
            seen_tests_in_batch = set()
            for j, rec in enumerate(chunk):
                seq = b_idx * 10 + j + 1
                item_id = f"{prefix}-{seq:03d}"
                assert rec["test_id"] not in seen_tests_in_batch
                seen_tests_in_batch.add(rec["test_id"])
                blind_items.append({"item_id": item_id, "headline": rec["headline"]})
                monadic_mapping[item_id] = {
                    "test_id": rec["test_id"],
                    "arm": rec["arm"],
                    "half": half_tag,
                    "batch_id": batch_id,
                }
            monadic_batches.append({"batch_id": batch_id, "half": half_tag, "items": blind_items})

    # Build Counterbalanced Pairwise blind batches (10 Pass-1 + 10 Pass-2 exact swapped)
    p1_raw = []
    p2_raw = []
    for row in selected.itertuples(index=False):
        p1_is_ab = (int(hashlib.sha256(f"20261209:{row.test_id}".encode("utf-8")).hexdigest()[:8], 16) % 2) == 0
        opt1_p1, opt2_p1 = (row.headline_a, row.headline_b) if p1_is_ab else (row.headline_b, row.headline_a)
        p1_raw.append({
            "test_id": row.test_id,
            "order": "ab" if p1_is_ab else "ba",
            "option_1": opt1_p1,
            "option_2": opt2_p1,
        })
        p2_raw.append({
            "test_id": row.test_id,
            "order": "ba" if p1_is_ab else "ab",
            "option_1": opt2_p1,
            "option_2": opt1_p1,
        })

    p1_perm = np.random.default_rng(2026120902).permutation(len(p1_raw))
    p2_perm = np.random.default_rng(2026120903).permutation(len(p2_raw))
    p1_shuf = [p1_raw[i] for i in p1_perm]
    p2_shuf = [p2_raw[i] for i in p2_perm]

    pairwise_batches: list[dict] = []
    pairwise_mapping: dict[str, dict] = {}
    for pass_num, items_list, prefix, batch_prefix in (
        (1, p1_shuf, "P1", "pair_p1"),
        (2, p2_shuf, "P2", "pair_p2"),
    ):
        for b_idx in range(10):
            batch_id = f"{batch_prefix}_{b_idx + 1:02d}"
            chunk = items_list[b_idx * 10 : (b_idx + 1) * 10]
            blind_items = []
            for j, rec in enumerate(chunk):
                seq = b_idx * 10 + j + 1
                item_id = f"{prefix}-{seq:03d}"
                blind_items.append({
                    "item_id": item_id,
                    "option_1": rec["option_1"],
                    "option_2": rec["option_2"],
                })
                pairwise_mapping[item_id] = {
                    "test_id": rec["test_id"],
                    "pass": pass_num,
                    "order": rec["order"],
                    "batch_id": batch_id,
                }
            pairwise_batches.append({"batch_id": batch_id, "pass": pass_num, "items": blind_items})

    # Zero-leakage check on every blind batch payload
    forbidden_tokens = ["upworthy", "confirmatory", "clicks", "impressions"] + [tid.lower() for tid in selected["test_id"]]
    for b in monadic_batches + pairwise_batches:
        serialized = json.dumps(b["items"], ensure_ascii=False).lower()
        for tok in forbidden_tokens:
            if tok in serialized:
                raise AssertionError(f"盲测批次 {b['batch_id']} 检测到泄漏关键词: {tok}")

    private_mapping = {
        "monadic": monadic_mapping,
        "pairwise": pairwise_mapping,
    }
    mapping_sha = _sha256_json(private_mapping)

    selected_meta = [
        {
            "test_id": row.test_id,
            "stratum": row.stratum,
            "z_abs": round(float(row.z_abs), 6),
        }
        for row in selected.itertuples(index=False)
    ]

    protocol = {
        "protocol_version": PROTOCOL_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "frozen_pre_run",
        "exploratory_csv_sha256": exp_sha,
        "confirmatory_csv_sha256": conf_sha,
        "confirmatory_quality": conf_quality,
        "disjoint_confirmatory_pool_size": len(clean),
        "population_stratum_counts": pop_counts,
        "sample_stratum_targets": {k: v for k, v in targets},
        "selected_pairs_count": len(selected),
        "selected_pairs": selected_meta,
        "blind_mapping_sha256": mapping_sha,
        "batch_design": {
            "monadic_batches": len(monadic_batches),
            "monadic_items": len(monadic_mapping),
            "pairwise_batches": len(pairwise_batches),
            "pairwise_judgments": len(pairwise_mapping),
            "paired_counterbalanced_passes": 2,
        },
        "preregistered_go_no_go_gate": {
            "primary_stratum": "z >= 1.96 (70 pairs = 35 z>=3.0 + 35 1.96<=z<3.0)",
            "gate_rule": "Dual-pass counterbalanced pairwise observed_pair_accuracy 95% pair-bootstrap CI lower bound > 0.50",
            "secondary_checks": [
                "Dual-pass counterbalanced pairwise vs Monadic regret/accuracy gain (95% CI)",
                "Dual-pass counterbalancing vs single-pass Pass-1 gain",
                "Position-bias audit (exact binomial p on Option 1 share + AB/BA swap consistency)",
                "neither/tie calibration monotonicity across z strata",
                "Frontier model vs confirmatory TF-IDF Logistic baseline",
            ],
        },
        "scientific_limitations": [
            "1. Evaluates frontier-model + blind protocol upper bound inside agent harness, not trueintent/runner.py HTTP API + hybrid_gated embedding pipeline.",
            "2. Pretraining contamination risk: Upworthy (2020 public archive) headlines may appear in frontier model pretraining corpora.",
            "3. Soft workspace isolation (zero-tool rule) + 10-item batch presentation rather than stateless 1-item HTTP isolation.",
            "4. US media headline clicks are a proxy benchmark, not Chinese e-commerce paid conversion or NetCVR.",
        ],
    }

    inputs_bundle = {
        "protocol_version": PROTOCOL_VERSION,
        "created_at": protocol["created_at"],
        "blind_mapping_sha256": mapping_sha,
        "monadic_batches": monadic_batches,
        "pairwise_batches": pairwise_batches,
        "private_mapping": private_mapping,
        "selected_pairs_ground_truth": [
            {
                "test_id": row.test_id,
                "article_group": row.article_group,
                "eyecatcher_id": row.eyecatcher_id,
                "stratum": row.stratum,
                "headline_a": row.headline_a,
                "headline_b": row.headline_b,
                "impressions_a": int(row.impressions_a),
                "impressions_b": int(row.impressions_b),
                "clicks_a": int(row.clicks_a),
                "clicks_b": int(row.clicks_b),
                "rate_a": float(row.rate_a),
                "rate_b": float(row.rate_b),
                "se": float(row.se),
                "z_abs": float(row.z_abs),
            }
            for row in selected.itertuples(index=False)
        ],
    }

    PROTOCOL_OUT.parent.mkdir(parents=True, exist_ok=True)
    INPUTS_OUT.parent.mkdir(parents=True, exist_ok=True)
    PROTOCOL_OUT.write_text(json.dumps(protocol, ensure_ascii=False, indent=2), encoding="utf-8")
    INPUTS_OUT.write_text(json.dumps(inputs_bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return protocol, inputs_bundle


if __name__ == "__main__":
    proto, _ = prepare_and_freeze()
    print(json.dumps({
        "protocol_version": proto["protocol_version"],
        "disjoint_confirmatory_pool_size": proto["disjoint_confirmatory_pool_size"],
        "population_stratum_counts": proto["population_stratum_counts"],
        "sample_stratum_targets": proto["sample_stratum_targets"],
        "blind_mapping_sha256": proto["blind_mapping_sha256"],
        "batch_design": proto["batch_design"],
    }, ensure_ascii=False, indent=2))

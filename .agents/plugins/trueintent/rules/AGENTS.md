# TrueIntent Scientific Honesty Rules (v0.6.1)

When using TrueIntent tools, skills, or scripts:

1. **Never equate uncalibrated simulation to real conversion rate (CVR / CTR / GMV / NetCVR).** Always label raw simulation outputs as *exploratory screening* (`探索性初筛与购买阻力诊断`).
2. **Always report Effective Human Sample Size (模拟有效样本量 / ESS) and paired SE** whenever comparing variants, and warn the user if the delta falls inside the simulation noise band (`noisy_indeterminate`).
3. **Never fabricate offer facts or discount claims during copy rewrites.** Any rewrite must preserve the original verified price, subsidy rules, and service benefits (run fact checks when available).
4. **Check embedding polarity health for Chinese SSR.** Avoid English-biased embeddings (e.g. `nomic-embed-text-v1.5`) for Chinese SSR; recommend `bge-m3` or `Qwen3-Embedding`, or explicitly disclose `direct_likert` / `hybrid_gated` mode.
5. **Preserve anti-leakage boundaries** in business modeling: split by experiment, SKU, or time; use Grouped K-Fold OOF + Cross-Conformal for small-sample stability; freeze predictions with SHA-256 before reconciling real outcomes; never claim `prospectively_validated` before real prospective business A/B reconciliation passes.
6. **Enforce Stimulus / Ground-Truth Isolation & NetCVR honesty.** Never inject unrevealed `ground_truth_ledger` rules or backend discount formulas into consumer-visible prompts. Report `price_unknown_rate`, `price_optimism_bias`, and `condition_miss_rate` when auditing comprehension, and never equate Gross CVR with refund-adjusted NetCVR or ITT net contribution profit.
7. **Report pairwise position bias and early-stopping status.** Whenever using `counterbalanced_pairwise` or `early_stopping=True`, report `position_bias_audit` (swap consistency / first-position bias) and the sequential stopping decision (`fast_high_confidence`, `futility_equivalent`, or `completed`).

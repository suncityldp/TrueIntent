# TrueIntent v0.6.0 — 16 MCP Tools Reference

All 16 tools are exposed by the zero-dependency JSON-RPC 2.0 stdio server (`PYTHONPATH=backend python -m trueintent.mcp_server`).

## 1. Scenarios & Persona Panels (4 tools)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_list_anchor_packs` | List all 8 Chinese SSR anchor packs (including `appliance_3d_zh_v1`) | *(none)* |
| `trueintent_generate_personas` | Generate stratified, audited personas (offline instant template or LLM) | `scenario` (req), `count` (3–48), `product_price`, `use_llm`, `provider` |
| `trueintent_validate_personas` | Logic audit for budget contradictions, duplicates, diversity & weight concentration | `personas` (req), `product_price` |
| `trueintent_ground_personas_from_logs` | Invert grounded personas from anonymized clickstream funnel clusters + 90-day Q&A/review pain points | `scenario` (req), `session_clusters` (req), `pain_points`, `target_panel_size` (12), `product_price`, `seed` |

## 2. Comprehension, PDP Sequence & Offer Simulation (7 tools)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_audit_stimulus_comprehension` | Physically isolated stimulus-vs-ground-truth perception audit (`price_unknown_rate`, `price_optimism_bias`, `condition_miss_rate`, refund warning) | `visible_stimulus` (req), `ground_truth_ledger` (req), `personas` (req), `provider` (req), `cautious_prior` (`true`), `seed` |
| `trueintent_evaluate_pdp_sequence` | Two-stage above-the-fold bounce gate + adjacent-slot visual cosine redundancy (`> 0.88`) + appliance top-3 proof audit | `title` (req), `media_slots` (req, 2–10 items), `price_banner`, `category` (`appliance`), `personas`, `provider`, `progressive_reveal`, `redundancy_threshold` (`0.88`) |
| `trueintent_compare_offers` | Multi-variant offer simulation with truth isolation, counterbalanced pairwise judging, early stopping, `hybrid_gated` SSR, 3D appliance projection, VLM vision, cache & committee | `experiment` (req), `evaluation_protocol` (`monadic` \| `counterbalanced_pairwise`), `scoring_mode` (`auto` \| `ssr` \| `direct_likert` \| `hybrid_gated`), `early_stopping`, `isolate_ground_truth`, `save` |
| `trueintent_followup_hesitant` | 1-round What-if follow-up probe on the 3–5 lowest-scoring/hesitant personas of a saved run | `experiment_id` (req), `question` (req), `provider` (req), `variant_id`, `persona_ids`, `max_personas` (`5`) |
| `trueintent_cache_status` | Inspect or clear SQLite request-level LLM & Embedding content-hash cache | `action` (`stats` \| `clear`) |
| `trueintent_uncertainty_calibration` | Check ESS intra-model correlation $\rho$ calibration state (conservative 0.25 vs empirical) | `outcome_metric` (`paid_rate` \| `click_rate`) |
| `trueintent_optimize_ssr_temperature` | Grid-search optimal SSR softmax temperature against human 5-level distributions or scores | `response_vectors` (req), `anchor_vectors` (req), `target_distributions`, `target_scores`, `candidate_temperatures`, `anchor_set_version` |

## 3. Business Conversion Modeling, NetCVR & Pre-Launch Reconciliation (5 tools)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_import_business_data` | Validate & import historical conversion CSV/XLSX/JSON/Parquet (including optional NetCVR/refund/delay/cost columns) with SHA-256 provenance | `file_path` or `csv_text`, `filename` |
| `trueintent_list_business_imports` | List imported historical datasets with SHA-256 hashes & row counts | *(none)* |
| `trueintent_train_business_model` | Leak-free grouped holdout training with Grouped K-Fold OOF, Cross-Conformal intervals, sample-size adaptive routing (`PairwiseDeltaGLM` for $G < 80$) & Two-Tower `CascadedNetCVRModel` | `import_sha256` (req), `split` (`experiment` \| `sku` \| `time`), `calibration` (`none` \| `both`), `strategy` (`oof_adaptive` \| `legacy_split`), `target` (`paid_rate` \| `net_paid_rate`), `prediction_interval_alpha`, `feature_file_paths` |
| `trueintent_freeze_business_forecast` | Score pre-launch candidate variants and freeze an immutable SHA-256 forecast package | `model_id` (req), `model_name` (req, e.g. `pairwise_delta_glm_platt`, `cascaded_netcvr_platt`, `catboost_platt`, `logistic_platt`), `input_file_path` or `input_csv_text`, `feature_file_paths`, `preregistration_path` |
| `trueintent_reconcile_business_forecast` | Independently rescore frozen forecast against actual outcomes (Log Loss, ECE, ITT Gross/NetCVR & Net Contribution Profit per 100 assigned users, preregistration verdict) | `forecast_id` (req), `outcome_file_path` or `outcome_csv_text`, `outcome_filename` |

## Recommended Decision Recipes

### Recipe A: E-Commerce Appliance Promo Pre-Launch Check
1. `trueintent_ground_personas_from_logs` (or `trueintent_generate_personas` + `trueintent_validate_personas`)
2. `trueintent_audit_stimulus_comprehension` (verify consumers can compute the real final price from visible copy/images alone)
3. `trueintent_evaluate_pdp_sequence` (check above-the-fold retention & adjacent visual redundancy `> 0.88`)
4. `trueintent_compare_offers` with `isolate_ground_truth=True`, `evaluation_protocol="counterbalanced_pairwise"`, `scoring_mode="hybrid_gated"`, `anchor_version="appliance_3d_zh_v1"`, `early_stopping=True`
5. `trueintent_followup_hesitant` on hesitant personas to verify concrete remedies before changing copy

### Recipe B: Small-Sample Business Calibration ($G = 15\text{–}79$ Experiments) or High-Refund NetCVR
1. `trueintent_import_business_data`
2. `trueintent_train_business_model` with `strategy="oof_adaptive"`, `calibration="both"`, `prediction_interval_alpha=0.1` (and `target="net_paid_rate"` if `refunded_orders` / `net_paid_users` are present)
3. `trueintent_freeze_business_forecast` using `pairwise_delta_glm_platt` (small sample) or `cascaded_netcvr_platt` (refund-adjusted NetCVR)
4. After launch, run `trueintent_reconcile_business_forecast` and review `observed_net_and_profit_ranking`

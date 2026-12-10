# TrueIntent v0.7.1 — 21 MCP Tools Reference

All 21 tools are exposed by the zero-dependency JSON-RPC 2.0 stdio server (`PYTHONPATH=backend python -m trueintent.mcp_server`).

## 大白话速查示例（给非技术同事与零 Key 智能体看这一段）

- **零本地模型 / 零 API Key 宿主代评（Codex / Claude Code 直跑）**：
  1. 调 `trueintent_prepare_host_judging`，传 `scenario`（如 `"ab_compare"` / `"shelf_compare"` / `"concept_pricing"` / `"promo_compliance"` / `"followup_hesitant"`）和 `payload`（不用 `provider`，可省 `personas`）；
  2. 由你（宿主智能体，优先无工具独立子代理分批）逐条扮演 `task.prompt["消费者"]` 打分，严格按 `expected_response_schema` 返回 JSON；
  3. 调 `trueintent_aggregate_host_judging` 传回 `packet_id` 和 `judgments`，拿精准份额、ESS、位置偏置审计与 Van Westendorp 区间。
- **查促销坑（0 模型秒出）**：调用 `trueintent_scan_promo_compliance`，把页面看到的标题/文案/价格横幅放进 `visible_stimulus`，把后台真实最低价与门槛条件放进 `ground_truth_ledger`，立刻返回风险分（0–100）和核对清单。
- **对比竞品货架（外部模型版）**：先用 `trueintent_generate_personas`（`use_llm=false`）瞬间生成 6–12 位挑刺顾客，再把 2–6 个商品传给 `trueintent_compare_shelf`，系统会自动隐藏 `is_self` 标记并轮换货架顺位。
- **测新品定价 & 心理价带（外部模型版）**：用 `trueintent_test_concept_pricing`，分别设 `mode="price_ladder"` 找涨价断崖、设 `mode="van_westendorp"` 算 `PMC–PME` 心理可接受价带、或设 `mode="concept_compare"` 让顾客盲评 2–6 个新品概念。

---

## 0. Zero-API-Key Host-Agent Blind Judging (2 tools, v0.7.1)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_prepare_host_judging` *(v0.7.1)* | Step 1 of zero-API mode: synthesize offline personas if omitted, enforce truth isolation / slot rotation / `方案甲乙` masking, and emit a blinded task packet without external LLM calls | `scenario` (`ab_compare` \| `shelf_compare` \| `concept_pricing` \| `comprehension_audit` \| `promo_compliance` \| `followup_hesitant`), `payload` (no `provider` needed), `persona_count` (`6`), `host_model`, `seed` |
| `trueintent_aggregate_host_judging` *(v0.7.1)* | Step 2 of zero-API mode: align host-agent JSON responses by `prompt_hash` FIFO queue and compute weighted shares, Kish ESS, position-bias p-value, Van Westendorp curves & loss diagnostics | `packet_id` (req), `judgments` (list or `{task_id: response}` dict), `host_model`, `save` (`true`) |

## 1. Scenarios & Persona Panels (4 tools)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_list_anchor_packs` | List all 8 Chinese SSR anchor packs (including `appliance_3d_zh_v1`) | *(none)* |
| `trueintent_generate_personas` | Generate stratified, audited personas (offline instant template or LLM) | `scenario` (req), `count` (3–48), `product_price`, `use_llm`, `provider` |
| `trueintent_validate_personas` | Logic audit for budget contradictions, duplicates, diversity & weight concentration | `personas` (req), `product_price` |
| `trueintent_ground_personas_from_logs` | Invert grounded personas from anonymized clickstream funnel clusters + 90-day Q&A/review pain points | `scenario` (req), `session_clusters` (req), `pain_points`, `target_panel_size` (12), `product_price`, `seed` |

## 2. Four-Scenario Screening, Comprehension, PDP Sequence & Simulation (10 tools)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_compare_shelf` *(v0.7.0)* | Multi-product competitor shelf comparison (2–6 items) with hidden `is_self`/ID anti-leakage, cyclic slot rotation + `"none"` option, weighted share, win/loss diagnostics, Kish ESS & position-bias audit | `items` (req, 2–6), `personas` (req), `provider` (req), `category_context`, `cautious_prior` (`true`), `randomize_shelf_order` (`true`), `seed` |
| `trueintent_scan_promo_compliance` *(v0.7.0)* | Two-layer promo anti-misleading check: Layer 1 deterministic 5-rule scanner (0 LLM calls, score 0–100 + compliant disclosure checklist) + Layer 2 optional truth-isolated AI shopper comprehension audit | `visible_stimulus` (req), `ground_truth_ledger` (req), `run_llm_audit` (`false`), `personas`, `provider`, `cautious_prior` (`true`), `seed` |
| `trueintent_test_concept_pricing` *(v0.7.0)* | Early concept & pricing workbench: `price_ladder` (2–6 prices + cliff detection), `van_westendorp` (1 call/persona returning PMC/PME/OPP/IDP), or `concept_compare` (2–6 concepts ranked with ESS & paired SE) | `mode` (req: `price_ladder` \| `van_westendorp` \| `concept_compare`), `personas` (req), `provider` (req), `concept_title`, `concept_description`, `core_benefits`, `price_points`, `concepts`, `cautious_prior` (`true`), `seed` |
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

### Recipe A: Zero-API Host-Agent Loop (`v0.7.1`, No Local Model / No Cloud Key)
1. Call `trueintent_prepare_host_judging` (`scenario="ab_compare" | "shelf_compare" | "concept_pricing" | "promo_compliance" | "followup_hesitant"`).
2. Host agent judges each `task` independently strictly matching `expected_response_schema` (ideally via stateless subagents).
3. Call `trueintent_aggregate_host_judging` with `packet_id` and `judgments` to obtain full calibrated metrics & caveats.

### Recipe B: 4-Scenario External/Local API Screening (`v0.7.0+`)
- **Competitor Shelf Check**: `trueintent_compare_shelf` (hide `is_self`, enable `randomize_shelf_order=True`, report `choice_share`, `no_buy_share`, `self_diagnostics.lost_to_competitors`, ESS & `position_bias_audit`).
- **Promo Compliance Pre-Check**: `trueintent_scan_promo_compliance` with `run_llm_audit=False` for instant 0-LLM 5-rule diagnostics, or `run_llm_audit=True` to pair deterministic findings with isolated AI perception metrics.
- **New Concept & Pricing Probe**: `trueintent_test_concept_pricing` (`price_ladder` for cliff checks, `van_westendorp` for PMC–PME / OPP / IDP acceptable band, `concept_compare` for 2–6 concept ranking; always report paired SE & ESS and frame `exploratory_revenue_index` as exploratory only).
- **A/B Copy & Poster Screening**: `trueintent_compare_offers` with `isolate_ground_truth=True`, `evaluation_protocol="counterbalanced_pairwise"`, `scoring_mode="hybrid_gated"`, `early_stopping=True`.

### Recipe C: Small-Sample Business Calibration ($G = 15\text{–}79$) or High-Refund NetCVR
1. `trueintent_import_business_data`
2. `trueintent_train_business_model` with `strategy="oof_adaptive"`, `calibration="both"`, `prediction_interval_alpha=0.1` (and `target="net_paid_rate"` if `refunded_orders` / `net_paid_users` are present)
3. `trueintent_freeze_business_forecast` using `pairwise_delta_glm_platt` (small sample) or `cascaded_netcvr_platt` (refund-adjusted NetCVR)
4. After launch, run `trueintent_reconcile_business_forecast` and review `observed_net_and_profit_ranking`

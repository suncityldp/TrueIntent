# TrueIntent v0.8.0 — 24 MCP Tools Reference

All 24 tools are exposed by the zero-dependency JSON-RPC 2.0 stdio server (`PYTHONPATH=backend python -m trueintent.mcp_server`).

## 大白话速查示例（给非技术同事与零 Key 智能体看这一段）

- **移动端 App 购买链路防剧透排雷（`v0.8.0` 新增）**：
  - 如有长截图先调 `trueintent_slice_long_screenshot` 切分入库拿到 `material_id` 序列；
  - 单链路评估用 `trueintent_evaluate_app_journey`；对比**两个平台下单录屏/链路**（如抖音 vs 淘宝，各自支持独立平台与底价账本）用 `trueintent_compare_app_journeys`；
  - 无外部 API Key 时，调 `trueintent_prepare_host_judging(scenario="journey_funnel")` → 按 `round_status="next_step_required"` 逐轮只看当前步截图 `image_paths` 盲评 → `aggregate` 至 `round_status="completed"`。
- **零本地模型 / 零 API Key 宿主代评（Codex / Claude Code 直跑）**：
  1. 调 `trueintent_prepare_host_judging`，传 `scenario`（`ab_compare` / `shelf_compare` / `concept_pricing` / `promo_compliance` / `followup_hesitant` / `journey_funnel`）和 `payload`（不用 `provider`，可省 `personas`）；
  2. 由宿主智能体（优先无工具独立子代理分批）查看 `prompt` 与可选 `image_paths` 逐条打分，严格按 `expected_response_schema` 返回 JSON；
  3. 调 `trueintent_aggregate_host_judging` 传回 `packet_id` 和 `judgments`，拿精准份额、ESS、位置偏置审计、Van Westendorp 区间与步级留存漏斗。
- **查促销坑（0 模型秒出）**：调用 `trueintent_scan_promo_compliance`，把页面看到的标题/文案/价格横幅放进 `visible_stimulus`，把后台真实最低价与门槛条件放进 `ground_truth_ledger`。

---

## 0. Zero-API-Key Host-Agent Blind Judging (2 tools, v0.7.1 / v0.8.0)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_prepare_host_judging` *(v0.8.0)* | Step 1 of zero-API mode: synthesize offline personas if omitted, enforce truth isolation / slot rotation / `方案甲乙` masking, attach local `image_paths` when available, and start anti-spoiler step rounds for `journey_funnel` | `scenario` (`ab_compare` \| `shelf_compare` \| `concept_pricing` \| `comprehension_audit` \| `promo_compliance` \| `followup_hesitant` \| `journey_funnel`), `payload` (no `provider` needed), `persona_count` (`6`), `host_model`, `seed` |
| `trueintent_aggregate_host_judging` *(v0.8.0)* | Step 2 of zero-API mode: replay FIFO `prompt_hash` judgments (or advance active non-abandoning personas to the next `journey_funnel` round) and compute weighted shares, Kish ESS, position-bias audit, Van Westendorp & step funnel | `packet_id` (req), `judgments` (list or `{task_id: response}` dict), `host_model`, `save` (`true`) |

## 1. Mobile App Ingest & Multi-Step Purchase Journey (3 tools, v0.8.0)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_slice_long_screenshot` *(v0.8.0)* | Zero-LLM mobile long-screenshot slicer: reads a local tall scrolling image file, tiles by phone aspect ratio with overlap, stores frames as `material_id`s, and suggests `stage_type_guess` / `user_action_guess` | `file_path` (req), `target_aspect_ratio` (`1.9`), `overlap_ratio` (`0.12`), `max_slices` (`10`) |
| `trueintent_evaluate_app_journey` *(v0.8.0)* | N-step anti-spoiler App purchase journey simulation: reveals only step `k` + prior memory (never future steps or `ground_truth_ledger`), halts on `"abandon"`, outputs retention funnel, `price_shock_vs_step1`, `top_dropoff_step`, `ground_truth_price_gap`, ESS & verbatim quotes | `steps` (req, 2–12), `personas` (req), `provider` (req), `app_platform` (`douyin` \| `taobao` \| `tmall` \| `pdd` \| `jd` \| `xiaohongshu` \| `other`), `journey_name`, `ground_truth_ledger`, `cautious_prior` (`true`), `seed` |
| `trueintent_compare_app_journeys` *(v0.8.0)* | Paired cross-platform App purchase journey A/B comparison on the same persona panel (independent `app_platform` and `ground_truth_ledger` per journey), returning terminal completion diff, paired SE, noise verdict (`signal_above_noise` / `noisy_indeterminate`) & full per-journey funnels | `journey_a` (req: `{id, name, app_platform, steps, ground_truth_ledger?}`), `journey_b` (req), `personas` (req), `provider` (req), `cautious_prior` (`true`), `seed` |

## 2. Scenarios & Persona Panels (4 tools)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_list_anchor_packs` | List all 8 Chinese SSR anchor packs (including `appliance_3d_zh_v1`) | *(none)* |
| `trueintent_generate_personas` | Generate stratified, audited personas (offline instant template or LLM) | `scenario` (req), `count` (3–48), `product_price`, `use_llm`, `provider` |
| `trueintent_validate_personas` | Logic audit for budget contradictions, duplicates, diversity & weight concentration | `personas` (req), `product_price` |
| `trueintent_ground_personas_from_logs` | Invert grounded personas from anonymized clickstream funnel clusters + 90-day Q&A/review pain points | `scenario` (req), `session_clusters` (req), `pain_points`, `target_panel_size` (12), `product_price`, `seed` |

## 3. Screening, Comprehension, PDP Sequence & Simulation (10 tools)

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

## 4. Business Conversion Modeling, NetCVR & Pre-Launch Reconciliation (5 tools)

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `trueintent_import_business_data` | Validate & import historical conversion CSV/XLSX/JSON/Parquet (including optional NetCVR/refund/delay/cost columns) with SHA-256 provenance | `file_path` or `csv_text`, `filename` |
| `trueintent_list_business_imports` | List imported historical datasets with SHA-256 hashes & row counts | *(none)* |
| `trueintent_train_business_model` | Leak-free grouped holdout training with Grouped K-Fold OOF, Cross-Conformal intervals, sample-size adaptive routing (`PairwiseDeltaGLM` for $G < 80$) & Two-Tower `CascadedNetCVRModel` | `import_sha256` (req), `split` (`experiment` \| `sku` \| `time`), `calibration` (`none` \| `both`), `strategy` (`oof_adaptive` \| `legacy_split`), `target` (`paid_rate` \| `net_paid_rate`), `prediction_interval_alpha`, `feature_file_paths` |
| `trueintent_freeze_business_forecast` | Score pre-launch candidate variants and freeze an immutable SHA-256 forecast package | `model_id` (req), `model_name` (req, e.g. `pairwise_delta_glm_platt`, `cascaded_netcvr_platt`, `catboost_platt`, `logistic_platt`), `input_file_path` or `input_csv_text`, `feature_file_paths`, `preregistration_path` |
| `trueintent_reconcile_business_forecast` | Independently rescore frozen forecast against actual outcomes (Log Loss, ECE, ITT Gross/NetCVR & Net Contribution Profit per 100 assigned users, preregistration verdict) | `forecast_id` (req), `outcome_file_path` or `outcome_csv_text`, `outcome_filename` |

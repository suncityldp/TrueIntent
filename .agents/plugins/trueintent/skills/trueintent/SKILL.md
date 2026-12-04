---
name: trueintent
description: >-
  Run calibrated marketing offer experiments, persona panel validation & generation,
  multi-scenario Chinese SSR comparison, What-if follow-up probes on hesitant personas,
  and real-data conversion calibration using the TrueIntent engine.
---

# TrueIntent Experiment Workflow

Use this skill when the user wants to compare marketing copy/pricing offers, build or audit a synthetic consumer panel, probe hesitant personas with What-if follow-ups, or calibrate AI scores against historical conversion CSVs.

## Standard 5-Step Procedure

1. **Pick the Scenario Anchor Pack**
   - Call `trueintent_list_anchor_packs` (or check `backend/trueintent/ssr.py`) and select the matching pack:
     - `zh-v0.2` / `ecommerce_zh_v2`: 电商商品下单与优惠对比
     - `content_click_zh_v1`: 小红书 / 公众号 / B站标题与封面点击意愿
     - `saas_trial_zh_v1`: SaaS / 软件订阅试用与付费意愿
     - `event_signup_zh_v1`: 课程 / 活动报名意愿
     - `resume_interview_zh_v1`: 简历 / 合作邀约筛选意愿

2. **Generate & Validate the Persona Panel**
   - If the user has no personas yet, call `trueintent_generate_personas` with their `scenario`, `product_price`, and `count` (6 for quick screening, 12–24 for stable comparison).
   - Always run `trueintent_validate_personas` before launching a simulation to eliminate contradictory budgets, duplicate profiles, or zero budget tension.

3. **Run Comparison (with Caching, ESS & Optional Multi-Model Committee)**
   - Keep `provider.use_cache = true` so unchanged variants and anchor embeddings are served instantaneously from SQLite cache.
   - For high-stakes comparisons, set `provider.committee_chat_models` to 1–2 additional chat models to check cross-model consensus (`high_consensus` vs `conflict`).
   - Call `trueintent_compare_offers` (or CLI / HTTP API `/api/experiments`).

4. **Probe Hesitant Personas (What-if Follow-up)**
   - Inspect top barriers and low-scoring personas from the comparison result.
   - Call `trueintent_followup_hesitant` with a concrete candidate promise (e.g. "承诺免打孔安装且7天无理由包运费") to verify whether hesitant buyers actually convert before investing in full copy rewrites.

5. **Calibrate & Reconcile Against Real Historical Data (Full MCP Pipeline)**
   - Never claim real-world CVR from uncalibrated simulation scores alone.
   - Use the full MCP business calibration chain:
     1. `trueintent_import_business_data` (validate & import historical CSV/XLSX)
     2. `trueintent_train_business_model` (grouped holdout Logistic/CatBoost + optional AI features + Platt/Isotonic calibration)
     3. `trueintent_freeze_business_forecast` (SHA-256 pre-launch forecast freeze)
     4. `trueintent_reconcile_business_forecast` (independent reconciliation with GMV/refund/contribution profit & verdict)
   - Optionally inspect dynamic empirical $\rho$ calibration via `trueintent_uncertainty_calibration` and tune SSR temperature via `trueintent_optimize_ssr_temperature`.

## Embedding-Free & Multimodal Modes

- **No Embedding Required**: Leave `provider.embedding_model` blank (or set `scoring_mode: "direct_likert"`) to run in embedding-free structured Direct Likert mode with zero local BGE-M3 setup.
- **Cross-Endpoint Committee**: Use `provider.committee_endpoints` (`[{base_url, chat_model, api_key, label}]`) to mix local LM Studio models with cloud APIs in one consensus check.
- **Vision Mode**: Upload poster images via `POST /api/materials/upload`, attach `image_material_id` to `product` or `variants`, and set `provider.enable_vision: true`.

## Reporting Checklist

Always report:
- Variant scores, 4–5 top-two-box shares, and top barriers;
- **Simulation Effective Sample Size (模拟有效样本量)**, paired SE, and confidence level (`uncertainty.verdict_text`);
- Cache hit counts (`resource_usage.chat_cache_hits`, `embedding_cache_hits`);
- Multi-model committee consensus (if enabled);
- Clear boundary reminder that uncalibrated simulation is exploratory screening only.

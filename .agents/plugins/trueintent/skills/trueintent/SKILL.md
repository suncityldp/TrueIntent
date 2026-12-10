---
name: trueintent
description: >-
  Run TrueIntent v0.6.1 calibrated marketing offer experiments: stimulus/ground-truth
  comprehension audits, double-blind counterbalanced pairwise comparisons, hybrid gated
  3D appliance SSR, progressive PDP media sequence audits, log-grounded persona inversion,
  What-if follow-up probes, and Grouped OOF / Cascaded NetCVR conversion calibration
  via 16 MCP tools.
---

# TrueIntent Experiment Workflow (v0.6.1)

Use this skill whenever the user wants to:
- Audit whether consumers actually understand an offer's real final price & mandatory conditions without seeing backend ground-truth rules;
- Compare 2+ marketing copy/pricing/creative variants with double-blind counterbalanced pairwise judging, Hybrid Gated SSR, 3D appliance orthogonal scoring, and anytime-valid early stopping;
- Evaluate a 2–10 slot Product Detail Page (PDP) media sequence for above-the-fold drop-off, visual redundancy (`> 0.88` cosine), and missing proof slots;
- Invert grounded consumer personas from anonymized clickstream funnel clusters + 90-day Q&A/review pain points (or generate & logically audit synthetic panels);
- Probe hesitant personas with 1-round What-if follow-ups before rewriting copy;
- Train leak-free business conversion models (Grouped K-Fold OOF + Cross-Conformal + PairwiseDeltaGLM / Two-Tower Cascaded NetCVR), freeze SHA-256 pre-launch forecasts, and reconcile real ITT Gross/NetCVR & Net Contribution Profit regret.

## Quick Entry Points

- **MCP Server (stdio, zero extra deps, 16 tools)**: `PYTHONPATH=backend python -m trueintent.mcp_server`
- **Local Web Workbench**: `powershell -ExecutionPolicy Bypass -File scripts/start-trueintent.ps1` (or `docker compose up --build`)
- **Official Plugin Bundle**: `.agents/plugins/trueintent/plugin.json` (includes `mcp_config.json`, `rules/AGENTS.md`, and this skill)
- **Full 16-Tool Schema & Recipe Reference**: see [references/tools-v0.6.md](references/tools-v0.6.md)

## Standard 6-Step Procedure (v0.6.0)

1. **Select Scenario Anchor Pack (`trueintent_list_anchor_packs`)**
   - `appliance_3d_zh_v1`: 3D orthogonal Chinese appliance pack (Value-for-Money × Urgency × Fulfillment Trust — zero extra LLM calls).
   - `zh-v0.2` / `ecommerce_zh_v2`: General Chinese e-commerce.
   - `content_click_zh_v1`, `saas_trial_zh_v1`, `event_signup_zh_v1`, `resume_interview_zh_v1`, `zh-v0.1`.
   - If no multilingual embedding (`bge-m3` / `Qwen3-Embedding`) is configured, leave `embedding_model` empty or use `scoring_mode="direct_likert"` — never use English-biased embeddings (e.g. `nomic-embed-text-v1.5`) for Chinese SSR.

2. **Ground or Generate & Audit Consumer Personas**
   - Preferred (when behavioral logs exist): `trueintent_ground_personas_from_logs` — filters instant-bounce clusters, derives 5D behavioral traits, and injects 90-day Q&A/review pain points into `concern` and `verification_checklist`.
   - Cold start: `trueintent_generate_personas` (offline instant template or LLM-customized) followed by `trueintent_validate_personas` to catch budget contradictions, duplicates, and weak price tension.

3. **Run Comprehension Audit & Progressive PDP Sequence Audit**
   - `trueintent_audit_stimulus_comprehension`: physically isolates `visible_stimulus` from `ground_truth_ledger`. Report `price_unknown_rate`, `price_optimism_bias`, `condition_miss_rate`, and any high-refund risk alert.
   - `trueintent_evaluate_pdp_sequence`: evaluates 2–10 PDP `media_slots` using a 2-stage above-the-fold bounce gate + adjacent-slot visual cosine redundancy (`> 0.88`) + appliance top-3 evidence check (`video_keyframe` / `spec_card`).

4. **Compare Offers with Counterbalanced Pairwise, Hybrid Gated SSR & Early Stopping**
   - Call `trueintent_compare_offers` with:
     - `isolate_ground_truth=True` (prevents backend discount/rule leakage into consumer prompts; since v0.6.1 the default `None` auto-isolates whenever a VisibleStimulus or GroundTruthLedger is supplied, otherwise runs are flagged `ground_truth_exposed_legacy`)
     - `evaluation_protocol="counterbalanced_pairwise"` (strongly preferred for 2-variant comparisons — Upworthy confirmatory retest showed `+10.71 pp` accuracy over 1–5 discrete monadic while eliminating position bias; double-blind `方案甲/方案乙` + `neither`, automatic order swap, outputs `position_bias_audit`)
     - `scoring_mode="hybrid_gated"` (prevents `lexical_positivity_trap` where polite rejection inflates SSR; in `monadic` `direct_likert` mode `intent_score_0_100` avoids 1–5 discrete tie collapse)
     - `early_stopping=True` (anytime-valid confidence sequence for winner/futility stopping; personas are batched in seeded segment-stratified order; the sequence covers LLM sampling noise only, not real-population differences)
     - `use_cache=True` (SQLite request-level hash cache), plus optional VLM vision & cross-endpoint committee.

5. **Probe Hesitant Personas (`trueintent_followup_hesitant`)**
   - Target the 3–5 lowest-scoring/hesitant personas with a concrete supplemental promise (e.g. free installation, trial pack, return shipping insurance) to measure attitude reversal before editing copy.
   - Never fabricate prices, subsidies, or warranties during copy rewrites.

6. **Calibrate Business Conversion & Reconcile NetCVR / Profit Regret**
   - `trueintent_import_business_data` → `trueintent_train_business_model` (`strategy="oof_adaptive"`, `target="net_paid_rate"` when refund columns exist, `split="experiment"|"sku"|"time"`) → `trueintent_freeze_business_forecast` (SHA-256 pre-launch lock) → `trueintent_reconcile_business_forecast` (ITT 3-layer Gross CVR / NetCVR / Net Contribution Profit per 100 assigned users).

## Mandatory Scientific Honesty Checklist

- Always label raw simulation outputs as **exploratory screening** (`探索性初筛与购买阻力诊断`) — never equate them to real CVR / CTR / GMV / NetCVR.
- Always report **Simulation Effective Sample Size (ESS)**, paired SE, and warn when results fall into `noisy_indeterminate`.
- Always report `position_bias_audit` when using `counterbalanced_pairwise`, and `price_unknown_rate` / `condition_miss_rate` when auditing comprehension.
- Never claim `prospectively_validated` without passing real prospective business A/B reconciliation.

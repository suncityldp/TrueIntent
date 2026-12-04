---
name: trueintent
description: >-
  Run calibrated marketing offer experiments, persona panel validation & generation,
  multi-scenario Chinese SSR comparison, What-if follow-up probes on hesitant personas,
  and real-data conversion calibration using the TrueIntent engine.
---

# TrueIntent Experiment Workflow

Use this skill when the user wants to compare marketing copy/pricing offers, build or audit a synthetic consumer panel, probe hesitant personas with What-if follow-ups, or calibrate AI scores against historical conversion CSVs.

## Quick CLI / MCP Entry Points

- **MCP Server (stdio)**: `PYTHONPATH=backend python -m trueintent.mcp_server`
- **Local Web Workbench**: `powershell -ExecutionPolicy Bypass -File scripts/start-trueintent.ps1`
- **Plugin Bundle**: `.agents/plugins/trueintent/plugin.json`

## Standard 5-Step Procedure

1. **Select Scenario Anchor Pack**: `zh-v0.2` / `ecommerce_zh_v2` (电商), `content_click_zh_v1` (内容点击), `saas_trial_zh_v1` (SaaS 试用), `event_signup_zh_v1` (课程/活动报名), `resume_interview_zh_v1` (简历/邀约筛选).
2. **Generate & Validate Personas**: Run `persona_tools.generate_personas` (offline or LLM) and `persona_tools.validate_personas` to eliminate budget contradictions, duplicates, and lack of price tension.
3. **Compare Offers with Request Cache, Optional Direct Mode, Vision & Cross-Endpoint Committee**: Keep `use_cache=True` to skip unchanged variants & anchor embeddings; leave `embedding_model` blank for zero-embedding Direct Likert mode; optionally attach `image_material_id` + `enable_vision=True` or configure `committee_endpoints` across local + cloud providers.
4. **What-if Follow-up**: Probe the 3–5 lowest-scoring/hesitant personas (`trueintent_followup_hesitant` / `POST /api/experiments/{id}/followup`) to test concrete promises before rewriting copy.
5. **Calibrate & Verify via MCP or CLI**: Report **Simulation Effective Sample Size (ESS)** (exploratory $\rho$ estimate when at least five independent experiments share the outcome type via `trueintent_uncertainty_calibration`) and paired SE. Run full business calibration end-to-end with `trueintent_import_business_data` $\rightarrow$ `trueintent_train_business_model` $\rightarrow$ `trueintent_freeze_business_forecast` $\rightarrow$ `trueintent_reconcile_business_forecast`.

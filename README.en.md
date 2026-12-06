# TrueIntent (真意)

![TrueIntent banner. A simulated panel compares two offers for the same air conditioner, with amber and jade light tracing purchase intent.](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>AI Consumer Simulation, Chinese SSR Diagnostics & NetCVR Conversion Calibration · Source-available for noncommercial use</strong><br/>
  <sub>Web Workbench · 16-Tool Zero-Dependency MCP Server · Agent Skill & Plugin (v0.6.0) · Chrome Visual Side Panel Extension · Docker Ready</sub>
</p>

<p align="center">
  <a href="README.md">简体中文</a> | <strong>English</strong>
</p>

<p align="center">
  <img alt="Version: v0.6.0" src="https://img.shields.io/badge/Version-v0.6.0-blue.svg" />
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 16" src="https://img.shields.io/badge/MCP%20Tools-16-orange.svg" />
</p>

**TrueIntent** is a source-available, noncommercial experimentation and calibration workbench for marketing offers, synthetic consumer simulation (Semantic-Similarity Rating, SSR), and real-world conversion modeling. Its core design principle is to **strictly separate engineering functionality, methodological validity, and business validity**—combining an accessible local/API offer-testing workbench with an anti-leakage, SHA-256-auditable conversion calibration engine and reproducible public benchmarks.

> **Scientific Honesty Statement**: Uncalibrated LLM consumer simulation is strictly for **exploratory screening and barrier diagnosis**—it must **never** be equated to real-world CTR, paid CVR, NetCVR, or causal uplift. TrueIntent explicitly reports **Simulation Effective Sample Size (ESS)**, pairwise position-bias audits, and simulation noise bands. `v0.6.0` ships the full architectural upgrade and two new public real-data benchmarks (Upworthy small-sample OOF & Alibaba CASCADE NetCVR); enterprise prospective business validity remains `exploratory` until real prospective A/B reconciliation passes for `v1.0.0`.

---

## What's New in v0.6.0

- **Stimulus / Ground-Truth Physical Isolation & Comprehension Audit**: Isolates consumer-visible stimuli (`VisibleStimulus`) from backend truth (`GroundTruthLedger`) to measure `price_unknown_rate`, `price_optimism_bias`, `condition_miss_rate`, and high-refund risk alerts.
- **Double-Blind Counterbalanced Pairwise & Anytime-Valid Early Stopping**: Adds `counterbalanced_pairwise` (`方案甲/方案乙/neither`, automatic order swapping, `position_bias_audit`) and sequential confidence-sequence early stopping (`fast_high_confidence` / `futility_equivalent`).
- **Hybrid Gated SSR & 3D Orthogonal Appliance Projection**: Introduces `hybrid_gated` scoring to defeat the `lexical_positivity_trap` (polite refusals inflating SSR) and adds `appliance_3d_zh_v1` (Value-for-Money × Urgency × Fulfillment Trust with zero extra chat calls).
- **Progressive PDP Media Sequence Audit & Log-Grounded Persona Inversion**: Two-stage above-the-fold bounce gate + adjacent-slot visual cosine redundancy (`> 0.88` alert) + appliance top-3 evidence check; inverts grounded personas from anonymized clickstream funnel clusters and 90-day Q&A/review pain points.
- **Grouped K-Fold OOF, Cross-Conformal, Two-Tower Cascaded NetCVR & ITT Profit Regret**: Small-sample adaptive routing (`PairwiseDeltaGLM` for $G < 80$), refund-adjusted Two-Tower `CascadedNetCVRModel` (`f_CVR × (1 - f_RFR)`), and ITT 3-layer Gross/NetCVR/Net Contribution Profit regret per 100 assigned users.

---

## Why TrueIntent? (Compared to Existing Open-Source Tools)

| Capability | Typical Simulation Libraries / Skills (`TinyTroupe`, `EDSL`, `PyMC SSR`) | **TrueIntent v0.6.0** |
| :--- | :--- | :--- |
| **Lifecycle Scope** | First half only: synthetic personas & focus groups | **End-to-end**: isolated comprehension audit + screening + **Grouped OOF & Cascaded NetCVR calibration & ITT profit reconciliation** |
| **Chinese SSR Guardrails** | Primarily English-focused; silent polarity collapse & polite-refusal traps | Polar-cosine audit, **8 Chinese scenario anchor packs** (incl. 3D appliance), **`hybrid_gated` positivity-trap defense**, plus Direct Likert fallback |
| **Anti-Hallucination & Bias Control** | Mostly prompt-based, single-model runs | **Stimulus-truth isolation** + **counterbalanced pairwise position-bias audit** + fact-checked rewrites + cross-endpoint committee |
| **Uncertainty & Anti-Leakage** | Rarely quantifies effective sample size or pre-launch locks | **ESS** + **anytime-valid early stopping** + **Cross-Conformal intervals** + **SHA-256 frozen forecasts & independent rescoring** |
| **Distribution & UX** | Mostly Python-only developer libraries | **Web Workbench + Docker + 16-Tool Zero-Dep MCP/Skill Plugin + Chrome Visual Capture Side Panel** |

---

## Architecture & Four Workspaces

```mermaid
flowchart LR
  A["1. Offer Studio & Audits<br/>Truth Isolation / 8 Anchor Packs (3D Appliance)<br/>Log Persona Grounding / PDP Sequence & Redundancy"] --> B["Simulation & Robustness Engine<br/>Counterbalanced Pairwise / Hybrid Gated / Early Stop<br/>SQLite Hash Cache / Multi-Model Committee / ESS"]
  B --> C["2. Run History<br/>Resumable Jobs / Zero-Call Replay<br/>What-if Follow-up Probes / SHA-256 Lock"]
  C -->|"Export Pre-Launch SSR & Audit Features"| D["3. Business Modeling & NetCVR<br/>Grouped OOF + Cross-Conformal<br/>PairwiseDeltaGLM / Cascaded NetCVR / ITT Profit Regret"]
  E["4. Benchmarks & Diagnostics<br/>11 Public Empirical Benchmarks<br/>Chinese SSR Root-Cause Audit"] --> D
  F["Lightweight Entry Points (v0.6.0)<br/>16-Tool MCP Server / Agent Skill & Plugin<br/>Chrome Viewport + Carousel Capture Extension"] --> B
  F --> D
```

1. **Offer Studio**: Ships with 3 appliance presets and 4 audience templates (including a **24-persona stratified Chinese appliance panel**, cap 100), **log-grounded persona inversion** (clickstream funnel clusters + 90-day Q&A/review pain points), cross-industry persona generation & logical validation, IPF raking, **8 pluggable scenario anchor packs** (including `appliance_3d_zh_v1`), **stimulus/ground-truth isolation & comprehension audit**, **counterbalanced pairwise judging with position-bias audit**, **anytime-valid early stopping**, **`hybrid_gated` scoring & Direct Likert fallback**, **progressive PDP media sequence & visual redundancy audit**, SQLite content-hash caching, cross-endpoint multi-model committee, VLM poster vision, ESS, fact-checked rewrites, and 1-round What-if follow-up probes.
2. **Run History**: Per-record persisted jobs (1–8 concurrency, cancellation, resume from checkpoint, targeted retry of failed items, zero-call SSR replay), SHA-256 prediction snapshot locking, and real outcome tracking with version history.
3. **Business Modeling**: Validated CSV/XLSX/JSON/Parquet ingestion (including optional NetCVR/refund/delay/cost columns), strict grouped holdouts (experiment / unseen SKU / time), **Grouped K-Fold OOF calibration & Cross-Conformal intervals**, small-sample adaptive routing (`PairwiseDeltaGLM` for $G < 80$), **Two-Tower `CascadedNetCVRModel`**, AI feature ablations (embeddings / SSR / Direct / comprehension / 3D appliance), SHA-256 frozen forecast packages, **ITT 3-layer Gross/NetCVR & Net Contribution Profit regret**, and preregistered automated verdicts (`PASS / FAIL / INCONCLUSIVE / BLOCKED`).
4. **Benchmarks & Diagnostics**: Public dataset benchmark registry (including the new **Upworthy small-sample OOF stability** and **Alibaba CASCADE NetCVR** benchmarks) plus Chinese SSR root-cause embedding diagnostics, with decoupled predictions/labels and independent recomputation.

---

## 1. Full Project Deployment & Usage (Web Workbench)

### Prerequisites
- Any OpenAI-compatible `/v1/chat/completions` endpoint (local LM Studio, Ollama, llama.cpp, or cloud APIs like OpenAI, DeepSeek, SiliconFlow, OpenRouter).
- **Zero-Embedding Mode (Quickest Start)**: Leave `embedding_model` blank (or set `scoring_mode: direct_likert`) to run structured 1–5 Direct Likert scoring—**no local `BGE-M3` setup required**.
- **Full Chinese SSR Mode (Optional)**: Use **`text-embedding-bge-m3`** (no prefix) or `Qwen3-Embedding`. Avoid English-biased embeddings (such as `nomic-embed-text-v1.5`), which suffer severe Chinese polarity collapse.

### Option 1A: One-Command Docker Deployment (Recommended)

```bash
git clone https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
docker compose up --build
```

Open `http://127.0.0.1:8000` in your browser. The compose file maps `host.docker.internal` automatically so the container can call host-local LM Studio/Ollama via `http://host.docker.internal:1234/v1`. All local SQLite state and artifacts persist in `./data`.

### Option 1B: Local Source Deployment

**macOS / Linux:**

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install && npm run build)
PYTHONPATH=backend uvicorn trueintent.api:app --host 127.0.0.1 --port 8000
```

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend; npm install; npm run build; cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-trueintent.ps1
```

### 3-Minute Walkthrough
Select **打开示例 (Open example)** for an appliance comparison without an API key or model. For commercial evaluation, contact [licensing](mailto:suncityldp@icloud.com).

1. **Connect Model**: Open `http://127.0.0.1:8000`, click **Model Settings → Auto-Detect Local** (probes ports `1234 / 1235 / 11434 / 8080`), or enter any cloud OpenAI-compatible URL and chat model. API keys remain strictly in memory and are never persisted.
2. **Generate & Audit Panel**: Click **Generate Industry Personas** (instant offline stratified templates or LLM-customized) and run **Persona Logic Validation** to catch budget contradictions or duplicate profiles.
3. **Run Comparison & What-if Follow-up**: Compare Variant A vs. B (optionally attach variant poster images for VLM vision testing, or add cross-endpoint committee models). Review **Simulation Effective Sample Size (ESS)** and top barriers, then switch to **Follow-up Hesitant Personas** to test whether a specific promise converts undecided shoppers.
4. **Business modeling example**. Download the [training data](examples/open-source-synthetic-business-demo.csv), [forecast inputs](examples/synthetic-business-demo-prediction.csv), and [reconciliation outcomes](examples/synthetic-business-demo-outcomes.csv). Train by experiment, select Logistic, freeze a forecast, and upload the matching outcomes. These synthetic files are for historical replay.

---

## 2. AI Agent Skill & MCP Plugin Deployment & Usage

TrueIntent ships a **zero-extra-dependency** JSON-RPC 2.0 MCP stdio server (`backend/trueintent/mcp_server.py`) alongside an official Agent Plugin bundle and standalone Skill so you can drive the entire engine natively inside **Claude Code, Cursor, Antigravity, Windsurf, or Cherry Studio**.

### Step 1: Install Backend Python Environment
Only Python dependencies (`pip install -r backend/requirements.txt`) are needed—**no frontend build and no background web server required**.

### Step 2: Choose an Integration Method

* **Method A: Official Plugin Bundle (Antigravity / Claude Code compatible, v0.6.0)**
  * Ready-to-load plugin directory at [`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json) bundling `plugin.json` (`v0.6.0`), `mcp_config.json`, 7 scientific honesty guardrails (`rules/AGENTS.md`), workflow instructions (`skills/trueintent/SKILL.md`), and the 16-tool quick reference (`references/tools-v0.6.md`).
* **Method B: Standalone Agent Skill**
  * Copy [`.agents/skills/trueintent/`](.agents/skills/trueintent/SKILL.md) (including `SKILL.md` and `references/tools-v0.6.md`) into your workspace `.agents/skills/trueintent/` or global skills directory.
* **Method C: Standard MCP Client Configuration (Cursor / Claude Desktop / Cherry Studio / Windsurf)**
  * Add this entry to your client's MCP configuration (replace `/path/to/TrueIntent` with your local clone path; on Windows use `.venv\Scripts\python.exe`):

```json
{
  "mcpServers": {
    "trueintent": {
      "command": "/path/to/TrueIntent/.venv/bin/python",
      "args": ["-m", "trueintent.mcp_server"],
      "cwd": "/path/to/TrueIntent",
      "env": {
        "PYTHONPATH": "backend"
      }
    }
  }
}
```

### All 16 Exposed MCP Tools (v0.6.0)

| Category | Tool Name | Purpose |
| :--- | :--- | :--- |
| **Scenarios & Personas** | `trueintent_list_anchor_packs` | List all 8 Chinese scenario SSR anchor packs (including `appliance_3d_zh_v1` 3D orthogonal pack) |
| | `trueintent_generate_personas` | Generate stratified, validated industry personas (instant offline mode or LLM mode) |
| | `trueintent_validate_personas` | Audit panel for budget contradictions, duplicates, diversity, and weight concentration |
| | `trueintent_ground_personas_from_logs` | **New in v0.6.0**: Invert grounded personas with continuous behavioral parameters from clickstream funnel clusters + 90-day Q&A/review pain points |
| **Audits & Simulation** | `trueintent_audit_stimulus_comprehension` | **New in v0.6.0**: Physically isolated stimulus-vs-ground-truth audit (`price_unknown_rate`, `price_optimism_bias`, `condition_miss_rate`, refund alert) |
| | `trueintent_evaluate_pdp_sequence` | **New in v0.6.0**: Two-stage above-the-fold PDP survival gate + adjacent-slot visual cosine redundancy (`> 0.88`) & proof-slot check |
| | `trueintent_compare_offers` | Compare offers with truth isolation, `counterbalanced_pairwise`, early stopping, `hybrid_gated`, 3D appliance projection, VLM vision, caching, committee & ESS |
| | `trueintent_followup_hesitant` | Run 1-round What-if follow-up on the lowest-scoring / hesitant personas of a saved experiment |
| | `trueintent_cache_status` | Inspect or clear the SQLite content-hash LLM & embedding cache |
| | `trueintent_uncertainty_calibration` | Inspect ESS correlation $\rho$ calibration status (conservative default `0.25` vs. empirically reconciled) |
| | `trueintent_optimize_ssr_temperature` | Grid-search optimal SSR temperature on held-out 5-level human distributions or scalar scores |
| **Business Modeling & NetCVR** | `trueintent_import_business_data` | Validate and ingest CSV/XLSX/JSON/Parquet historical conversion data (incl. refund/NetCVR/cost columns) with SHA-256 fingerprint |
| | `trueintent_list_business_imports` | List imported business dataset batches |
| | `trueintent_train_business_model` | Train leak-free grouped holdout models with Grouped OOF, Cross-Conformal intervals, `PairwiseDeltaGLM`, Two-Tower `CascadedNetCVRModel`, and AI feature ablations |
| | `trueintent_freeze_business_forecast` | Generate pre-launch predictions and freeze an immutable SHA-256 forecast package |
| | `trueintent_reconcile_business_forecast` | Independently reconcile frozen forecasts against actual outcomes (Log Loss, ECE, ITT 3-layer Gross/NetCVR & Net Contribution Profit regret, preregistered verdict) |

### Example Natural-Language Prompts
Once mounted, simply ask your AI assistant:
> *"Run a TrueIntent stimulus-vs-ground-truth comprehension audit on this ¥2,999 AC offer, then compare Variants A and B using `counterbalanced_pairwise` + `hybrid_gated` + `appliance_3d_zh_v1`, and probe the 5 most hesitant personas with a 6-year free compressor warranty."*
>
> *"Import our historical conversion + refund CSV into TrueIntent, train a Two-Tower Cascaded NetCVR model (`strategy=oof_adaptive`, `target=net_paid_rate`) grouped by experiment, freeze a forecast, and summarize held-out Net Log Loss and ECE."*

---

## 3. Chrome / Edge Side Panel Extension Deployment & Usage (v0.6.0)

Test live JD, Tmall, Amazon product pages, social drafts, or job listings directly in your browser—**capturing above-the-fold viewport screenshots for VLM vision, main carousel slots, and price/coupon overlays without copy-pasting**:

1. Start the TrueIntent backend (`docker compose up` or local `uvicorn`, default `http://127.0.0.1:8000`).
2. Open `chrome://extensions` (or `edge://extensions`) and enable **Developer mode**.
3. Click **Load unpacked** and select [`extensions/chrome-sidebar`](extensions/chrome-sidebar).
4. Click the TrueIntent toolbar icon $\rightarrow$ **Auto-Detect Local Model** $\rightarrow$ **Grab Current Page (captures viewport screenshot & carousel/coupon metadata)** $\rightarrow$ toggle ground-truth isolation or counterbalanced pairwise judging, edit Variant B, and run panel diagnosis + What-if follow-ups directly in the sidebar.

See [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md) for details.

---

## Reproducible Public Empirical Benchmarks (Zero Proprietary Data)

Full methodology, SHA-256 source checksums, and artifacts are documented in [`docs/experiment-results.md`](docs/experiment-results.md) and `reports/`:

**v0.6.0 Public Empirical Highlights**: Across 12 small-sample draws ($G=20/30/40$) evaluated on a fixed 200-experiment Upworthy holdout (1,441,820 impressions), `PairwiseDeltaGLM + Grouped OOF` reduced Log Loss estimation variance by **64.6%–99.8%** over v0.4.1 triple-split CatBoost and rescued 90% prediction intervals from total collapse (`width=1.0000 → 0.0265–0.0365`, empirical coverage `91.8%–96.5%`). On real high-refund Taobao streams (**Alibaba / Alimama CASCADE**, WWW 2026; 64,536 clicks, 51.10% refund rate given pay), Two-Tower `CascadedNetCVRModel` cut NetCVR Log Loss by **36.7%–37.0%** and Net ECE by **12.3×–19.2×** over naive gross models. [v0.6.0 Public Benchmarks Report (zh)](reports/v1-public-empirical-benchmarks.md)

The v0.4.1 replay used 60 separate Upworthy experiments. Direct and SSR improved the point estimates for log loss, and both experiment-level 95% intervals included zero. Six repeated Chinese A/A runs with the same model yielded mean absolute differences of 0.105, 0.131, and 0.100 for 6, 12, and 24 personas. [Validation report](reports/release-041-validation.md)

| Evaluation Axis | Public Dataset / Task | Key Empirical Results | Scientific Conclusion & Boundary | Report |
| :--- | :--- | :--- | :--- | :--- |
| **v0.6.0: Small-Sample Grouped OOF Stability & Coverage** | **Upworthy Confirmatory** (fixed 200-exp holdout, 1,441,820 impressions; 12 draws at $G=20/30/40$) | `PairwiseDeltaGLM + Grouped OOF` vs. v0.4.1 triple-split CatBoost: Log Loss variance **-99.82% / -64.59% / -98.90%**, ECE **-34.9% to -75.0%**, 90% interval width `1.0000 → 0.0265–0.0365` (empirical coverage `91.75%–96.48%`) | Confirms Grouped OOF + Cross-Conformal eliminates small-sample variance explosion & interval collapse; target is CTR | [Report (zh)](reports/v1-public-empirical-benchmarks.md) |
| **v0.6.0: High-Refund Real E-Commerce NetCVR** | **Alibaba / Alimama CASCADE** (WWW 2026; 4-day stream, 64,536 clicks, 51.10% post-pay refund rate) | Naive gross models overestimate true NetCVR (`1.055%`) by **~6×**; `v0.6.0` Two-Tower Cascaded NetCVR cuts Net Log Loss by **-36.7% to -37.0%** (`0.09425 → 0.05938`), Net ECE by **12.3×–19.2×** (`0.05309 → 0.00277`), and 90% width by **2.5×** | Proves separating gross conversion & refund risk is essential in high-refund e-commerce; observational stream, not copy A/B | [Report (zh)](reports/v1-public-empirical-benchmarks.md) |
| **A/B Business Modeling + AI Feature Ablation** | **Upworthy Research Archive** (120 randomized A/B tests, 405 rows, 937,287 impressions) | `catboost_plus_ssr_platt` holdout Log Loss **0.063455** / ECE **0.00102** (uncalibrated CatBoost ECE 0.03300 → **32× reduction**); 30-group holdout top-1 hit **40.0%**, 70-pair contrast MAE **0.371pp** | Calibration produced the largest gain. The SSR difference and top-choice hit rate are exploratory because model selection reused this holdout. The task measures clicks | [Report (zh)](reports/开源案例-Upworthy真实AB文案AI特征消融.md) |
| **Human 5-Point Intent Distribution & 40-Product Pricing** | **Twin-2K-500** (6 five-point surveys, 4,410 human labels + 40 priced products, N=2,058/item) | 5-point distribution: `BGE-M3 SSR` KS **0.8378** / Wasserstein **0.3647** (vs. Direct Likert 0.7802 / 0.4270, uniform 0.7258); 40-product cross-category zero-shot: **`ρ ≈ -0.10`** (human test-retest `+0.735`) | Reproduces SSR's smoother distributional fidelity while proving **uncalibrated zero-shot simulation cannot replace real conversion data** | [Report (zh)](reports/开源案例-Twin2K500真人五级意向分布复现.md) |
| **Chinese SSR Root-Cause Audit & Embedding Benchmark** | 4 historical control logs (180 vectors) + 60-item 9-class Chinese appliance stress set | `nomic-embed-text-v1.5` collapses Chinese polarity (`cos(L1,L5)=0.9468`, monotonicity 29.2%); switching to **`bge-m3`** restores `cos=0.5758`, 0 flags, 5/5 contrast groups passed | Identifies root cause of Chinese SSR distortion; `Direct Likert` remains sharper on irony / polite refusal (`ρ=0.940` vs. `0.808`)—combine both feature families | [Audit](reports/SSR-中文测量失真根因诊断.md) / [Benchmark](reports/中文向量模型-SSR压测横评.md) |
| **Cross-Budget Price Control & 24-Persona A/A Stability** | `qwen3.8-27b` + `bge-m3` (`zh-v0.2`, 4 concurrent) | Price drop (2999→2399) positive **3/3 runs** (mean `+0.321`, budget-sensitive `+0.862`); 24-persona A/A noise `|B-A|` drops from `0.186` (3-persona) to **`0.0122`** (SE=0.0683, action agreement 87.5%) | All engineering controls pass; small subgroups (4 personas) still fluctuate, so larger panels are for overall screening | [Report (zh)](reports/BGE-M3中文控制与大面板实测报告.md) |
| **Electronics Event Conversion & Unseen SKU Generalization** | **REES46 Electronics** (676,640 first views; 262,243 temporal holdout) | Category/brand/price Logistic Log Loss `0.16619 → 0.16003`; 7,180 unseen SKUs improved by `0.00228` | Validates structured baselines & unseen-SKU diagnostics; no ad copy or payment settlement logs | [Report (zh)](reports/REES46-电子家电事件转化基线.md) |
| **Randomized Causal Uplift (RCT)** | **Hillstrom Email RCT** (64,000 randomized users, 3 arms) | Men's/Women's email conversion uplift `+0.681pp / +0.311pp`, spend `+$0.77 / +$0.42`; binary IPW policy evaluator independently verified | Validates causal uplift & IPW policy rescorer; lacks raw email copy and SKU prices | [Report (zh)](reports/Hillstrom-首轮评测.md) |
| **Additional Public Benchmarks** | **UCI** (12,330 sessions), **OPeRA** (5,856 actions), **84.51° completejourney** (1.47M transactions) | All pinned with SHA-256 hashes, independent holdout baselines, and reproducible artifacts | Covers session conversion, next-action prediction, and observational coupon repeat purchase | [Index](docs/experiment-results.md) |

---

## Common CLI Tools & Testing

Activate your virtual environment with `PYTHONPATH=backend`:

```bash
# Run full fast regression test suite (200 passed, covering v0.6.0 isolation, pairwise, 3D appliance, PDP sequence, OOF & NetCVR)
PYTHONPATH=backend python -m pytest backend/tests -m "not slow" -q

# Build & type-check frontend
(cd frontend && npm run build)

# Download & SHA-256-verify public datasets (stored locally under ignored data/)
python -m trueintent.download upworthy
python -m trueintent.download twin-persona

# Reproduce headline public benchmarks (including v0.6.0 Upworthy OOF stability & Alibaba CASCADE NetCVR)
python scripts/evaluate_upworthy_business_ablation.py
python scripts/evaluate_twin_intent_distribution.py
python scripts/run_v1_upworthy_fixed_holdout_variance.py
python scripts/run_v1_cascade_netcvr_benchmark.py

# Launch zero-dependency MCP stdio server (16 tools)
python -m trueintent.mcp_server
```

---

## License & Commercial Authorization

- Source code is licensed under the [**PolyForm Noncommercial License 1.0.0**](LICENSE) (Source-Available, Noncommercial; see [`NOTICE`](NOTICE)):
  - ✅ **Permitted for free**: personal study, academic research, educational institutions, charitable/noncommercial organizations, and community contributions;
  - ❌ **Commercial use prohibited without authorization**: any commercial use—including internal enterprise production use, commercial SaaS/API hosting, paid extensions, or client consulting delivery—requires a separate written commercial license from the author.
- **Commercial Licensing Contact**: `suncityldp@icloud.com`
- `data/` is excluded via `.gitignore`: **no restricted third-party raw datasets are redistributed** in this repository.
- When running with commercial authorization on proprietary business data, deploy locally in an isolated environment and follow the data privacy and anti-leakage guidelines in [`CONTRIBUTING.md`](CONTRIBUTING.md).

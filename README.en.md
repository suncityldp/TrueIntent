# TrueIntent (真意)

![TrueIntent banner. A simulated panel compares two offers for the same air conditioner, with amber and jade light tracing purchase intent.](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>AI Consumer Simulation, Chinese SSR Diagnostics & Conversion Calibration · Source-available for noncommercial use</strong><br/>
  <sub>Web Workbench · 13-Tool Zero-Dependency MCP Server · Agent Skill & Plugin · Chrome Side Panel Extension · Docker Ready</sub>
</p>

<p align="center">
  <a href="README.md">简体中文</a> | <strong>English</strong>
</p>

<p align="center">
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 13" src="https://img.shields.io/badge/MCP%20Tools-13-orange.svg" />
</p>

**TrueIntent** is a source-available, noncommercial experimentation and calibration workbench for marketing offers, synthetic consumer simulation (Semantic-Similarity Rating, SSR), and real-world conversion modeling. Its core design principle is to **strictly separate engineering functionality, methodological validity, and business validity**—combining an accessible local/API offer-testing workbench with an anti-leakage, SHA-256-auditable conversion calibration engine and 9 reproducible public benchmarks.

> **Scientific Honesty Statement**: Uncalibrated LLM consumer simulation is strictly for **exploratory screening and barrier diagnosis**—it must **never** be equated to real-world CTR, paid CVR, or causal uplift. TrueIntent explicitly reports **Simulation Effective Sample Size (ESS)** and simulation noise bands, and clearly states empirical boundaries on every benchmark and synthetic demo.

---

## Why TrueIntent? (Compared to Existing Open-Source Tools)

| Capability | Typical Simulation Libraries / Skills (`TinyTroupe`, `EDSL`, `PyMC SSR`) | **TrueIntent** |
| :--- | :--- | :--- |
| **Lifecycle Scope** | First half only: synthetic personas & focus groups | **End-to-end**: synthetic screening + **real-world historical calibration & profit reconciliation** |
| **Chinese SSR Guardrails** | Primarily English-focused; silent polarity collapse on English embeddings | Built-in polar-cosine & monotonicity diagnostics, 7 pluggable Chinese scenario anchor packs, temperature grid-search, plus **embedding-free Direct Likert auto-fallback** |
| **Anti-Hallucination & Bias Control** | Mostly prompt-based, single-model runs | **Programmatic fact-checked copy rewrites** + **cross-endpoint multi-model committee consensus alerts** + **persona logical validator** |
| **Uncertainty & Anti-Leakage** | Rarely quantifies effective sample size or pre-launch locks | **Simulation Effective Sample Size (ESS, conservative prior + exploratory experiment-level estimate ρ)** + **SHA-256 frozen forecasts & independent rescoring** |
| **Distribution & UX** | Mostly Python-only developer libraries | **Web Workbench + Docker + 13-Tool Zero-Dep MCP/Skill Plugin + Chrome Side Panel Extension** |

---

## Architecture & Four Workspaces

```mermaid
flowchart LR
  A["1. Offer Studio<br/>Pluggable Anchor Packs / Persona Factory & Validator<br/>VLM Poster Vision / Promo Quote / Fact-Checked Rewrites"] --> B["Simulation & Robustness Engine<br/>SQLite Request Cache / Direct Likert Fallback<br/>Cross-Endpoint Committee / Empirical ESS"]
  B --> C["2. Run History<br/>Resumable Jobs / Zero-Call Replay<br/>What-if Follow-up Probes / SHA-256 Lock"]
  C -->|"Export Pre-Launch SSR Features"| D["3. Business Modeling<br/>Grouped Anti-Leakage Splits / CatBoost + AI Ablations<br/>Platt & Isotonic Calibration / Frozen Forecasts / Profit Reconciliation"]
  E["4. Benchmarks & Diagnostics<br/>9 Public Benchmarks<br/>Chinese SSR Root-Cause Audit"] --> D
  F["Lightweight Entry Points<br/>13-Tool MCP Server / Agent Skill & Plugin<br/>Chrome Side Panel Extension"] --> B
  F --> D
```

1. **Offer Studio**: Ships with 3 appliance presets and 4 audience templates (including a **24-persona stratified Chinese appliance panel**, cap 100), **cross-industry persona generation** (pet, SaaS, content, recruiting, general e-commerce), **logical persona validation**, visual IPF raking sliders, **7 pluggable scenario anchor packs** (e-commerce, content click, SaaS trial, event signup, resume screening), **embedding-free Direct Likert fallback**, **request-level SQLite content-hash caching**, **cross-endpoint multi-model committee consensus**, **multimodal VLM poster vision**, **Simulation Effective Sample Size (ESS)** with an exploratory $\rho$ estimate by outcome type, structured promotion quoting, fact-checked copy generation, and **1-round What-if follow-up probes on hesitant personas**.
2. **Run History**: Per-record persisted jobs (1–8 concurrency, cancellation, resume from checkpoint, targeted retry of failed items, zero-call SSR replay), SHA-256 prediction snapshot locking, and real outcome tracking with version history.
3. **Business Modeling**: Validated CSV/XLSX/JSON/Parquet ingestion, strict grouped holdouts (by experiment, unseen SKU, or time), **Logistic & CatBoost + AI feature ablations** (content embeddings / SSR / Direct ratings), SSR temperature optimization, out-of-sample Platt/Isotonic probability calibration, finite-sample prediction intervals, SHA-256 frozen forecast packages, independent outcome reconciliation (GMV, refunds, contribution profit, randomized assignment audit), and preregistered automated verdicts (`PASS / FAIL / INCONCLUSIVE / BLOCKED`).
4. **Benchmarks & Diagnostics**: Registry of 9 public dataset benchmarks plus Chinese SSR root-cause embedding diagnostics, with decoupled predictions/labels and independent recomputation.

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

* **Method A: Official Plugin Bundle (Antigravity / Claude Code compatible)**
  * Ready-to-load plugin directory at [`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json) bundling `plugin.json`, `mcp_config.json`, scientific honesty guardrails (`rules/AGENTS.md`), and workflow instructions (`skills/trueintent/SKILL.md`).
* **Method B: Standalone Agent Skill**
  * Copy [`.agents/skills/trueintent/SKILL.md`](.agents/skills/trueintent/SKILL.md) into your workspace `.agents/skills/trueintent/` or global skills directory.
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

### All 13 Exposed MCP Tools

| Category | Tool Name | Purpose |
| :--- | :--- | :--- |
| **Scenarios & Personas** | `trueintent_list_anchor_packs` | List all 7 Chinese scenario SSR anchor packs (e-commerce, content, SaaS, event, recruiting) |
| | `trueintent_generate_personas` | Generate stratified, validated industry personas (instant offline mode or LLM mode) |
| | `trueintent_validate_personas` | Audit panel for budget contradictions, duplicates, diversity, and weight concentration |
| **Simulation & Probes** | `trueintent_compare_offers` | Compare offers with request caching, Direct Likert fallback, VLM vision, cross-endpoint committee, and ESS |
| | `trueintent_followup_hesitant` | Run 1-round What-if follow-up on the lowest-scoring / hesitant personas of a saved experiment |
| | `trueintent_cache_status` | Inspect or clear the SQLite content-hash LLM & embedding cache |
| | `trueintent_uncertainty_calibration` | Inspect ESS correlation $\rho$ calibration status (conservative default `0.25` vs. empirically reconciled) |
| | `trueintent_optimize_ssr_temperature` | Grid-search optimal SSR temperature on held-out 5-level human distributions or scalar scores |
| **Business Calibration** | `trueintent_import_business_data` | Validate and ingest CSV/XLSX/JSON/Parquet historical conversion data with SHA-256 fingerprint |
| | `trueintent_list_business_imports` | List imported business dataset batches |
| | `trueintent_train_business_model` | Train grouped anti-leakage Logistic/CatBoost + AI feature ablations + Platt/Isotonic calibration |
| | `trueintent_freeze_business_forecast` | Generate pre-launch predictions and freeze an immutable SHA-256 forecast package |
| | `trueintent_reconcile_business_forecast` | Independently reconcile frozen forecasts against actual outcomes (Log Loss, ECE, GMV, refunds, contribution profit, verdict) |

### Example Natural-Language Prompts
Once mounted, simply ask your AI assistant:
> *"Use TrueIntent to generate and validate 12 stratified personas for a $29/mo AI note-taking SaaS, compare these two landing page copies in Direct Likert mode, and run a What-if follow-up on the 5 most hesitant personas offering a 14-day no-card free trial."*
>
> *"Import `examples/open-source-synthetic-business-demo.csv` into TrueIntent, train grouped holdout models with probability calibration, and summarize the holdout Log Loss and ECE."*

---

## 3. Chrome / Edge Side Panel Extension Deployment & Usage

Test live product pages, social media drafts, or job descriptions directly inside your browser without copy-pasting:

1. Start the TrueIntent backend (`docker compose up` or local `uvicorn`, default `http://127.0.0.1:8000`).
2. Open `chrome://extensions` (or `edge://extensions`) and enable **Developer mode**.
3. Click **Load unpacked** and select [`extensions/chrome-sidebar`](extensions/chrome-sidebar).
4. Click the TrueIntent toolbar icon to open the side panel $\rightarrow$ click **Auto-Detect Local Model** (leave embedding empty for Direct Likert mode) $\rightarrow$ click **Grab Current Page** $\rightarrow$ edit Variant B and run a 6-persona panel comparison plus What-if follow-up directly in the sidebar.

See [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md) for details.

---

## Reproducible Public Empirical Benchmarks (Zero Proprietary Data)

Full methodology, SHA-256 source checksums, and artifacts are documented in [`docs/experiment-results.md`](docs/experiment-results.md) and `reports/`:

The v0.4.1 replay used 60 separate Upworthy experiments. Direct and SSR improved the point estimates for log loss, and both experiment-level 95% intervals included zero. Six repeated Chinese A/A runs with the same model yielded mean absolute differences of 0.105, 0.131, and 0.100 for 6, 12, and 24 personas. [Validation report](reports/release-041-validation.md)

| Evaluation Axis | Public Dataset / Task | Key Empirical Results | Scientific Conclusion & Boundary | Report |
| :--- | :--- | :--- | :--- | :--- |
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
# Run full fast regression test suite (183 passed / 2 skipped on clean clone without data/; 185 passed with optional local datasets)
PYTHONPATH=backend python -m pytest backend/tests -m "not slow" -q

# Build & type-check frontend
(cd frontend && npm run build)

# Download & SHA-256-verify public datasets (stored locally under ignored data/)
python -m trueintent.download upworthy
python -m trueintent.download twin-persona

# Reproduce headline public benchmarks
python scripts/evaluate_upworthy_business_ablation.py
python scripts/evaluate_twin_intent_distribution.py

# Launch zero-dependency MCP stdio server (13 tools)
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

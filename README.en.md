# TrueIntent

![TrueIntent banner. A simulated panel compares two offers for the same air conditioner, with amber and jade light tracing purchase intent.](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>Catch misleading promo claims, competitor shelf losses, pricing cliffs, and mobile App drop-offs before launch</strong><br/>
  <sub>5-Scenario Web Workbench · Phone QR Recording/Screenshot Sync · 6-Tab Full-Parity Browser Extension · 24-Tool MCP &amp; Zero-API Host Skill (v0.8.0) · Source-Available, Noncommercial</sub>
</p>

<p align="center">
  <a href="README.md">简体中文</a> | <strong>English</strong>
</p>

<p align="center">
  <img alt="Version: v0.8.0" src="https://img.shields.io/badge/Version-v0.8.0-blue.svg" />
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 24" src="https://img.shields.io/badge/MCP%20Tools-24-orange.svg" />
  <img alt="Fast Regression: 221 Passed" src="https://img.shields.io/badge/Tests-221%20Passed-brightgreen.svg" />
</p>

<p align="center">
  <a href="#five-things-trueintent-does-for-you">5 Scenarios</a> ·
  <a href="#three-ways-to-start-in-3-minutes">Quickstart</a> ·
  <a href="#connecting-a-model-made-simple">Models</a> ·
  <a href="#why-not-just-ask-a-chatbot-directly">Guardrails</a> ·
  <a href="#grounding-with-real-historical-data">Real Data Calibration</a> ·
  <a href="#reproducible-public-benchmarks">Benchmarks</a> ·
  <a href="#tools-and-api-reference">Tools &amp; API</a> ·
  <a href="#license-and-commercial-authorization">License</a>
</p>

---

**TrueIntent** is a pre-launch screening workbench for e-commerce, product, and growth teams. Before spending ad budget or pushing a redesign live, use it to flag misleading promo fine print, **audit multi-step mobile App purchase journeys (Taobao, Douyin, PDD, JD) via phone QR capture**, see which competitor steals shoppers on a shared shelf, test new product concepts and price points, and calibrate thresholds against real store conversion and refund logs.

> **Honest Scope**: Uncalibrated LLM shopper simulation is strictly for **exploratory pre-launch screening, compliance audits, and friction diagnosis**, never a replacement for real CTR, paid CVR, NetCVR, or GMV. TrueIntent reports effective independent sample size (ESS), slot-position bias audits, and random-noise bands on every comparison.

---

**Branch preview** · The [decision workspace and sidebar](docs/review-budget.md) estimate 14-day retained conversion from early payments and refunds. Compare review budgets and open exported JSON shortlists in the browser extension.

[Appliance campaign evaluation](docs/campaign.md) · Freeze the day-three contribution forecast, then compare it with the baseline against day-14 settlement for every assigned user. Includes an offline CLI.

[Creator workspace](docs/creator.md) · Compare two headline or cover variants on one chosen outcome. Forecast 7- or 30-day views from the first 24 hours with chronological backtests by platform, account and format.

[Pre-publication checks](docs/preflight.md) · Check two drafts against a script, export covers in two aspect ratios and test title preferences against one channel’s history.

[Cover review and audience retention](docs/creator-vision.md) · Reverse the image order, verify script excerpts, preview frames locally and backtest title choices by audience at four funnel stages.

[Prediction ledger](docs/creator-ledger.md) · Lock a single-change title, cover or opening experiment before release, import seven-day outcomes and track calibration and errors by channel.

[Joint review](docs/creator-joint.md) · Compare title and cover combinations, inspect the first 30 seconds, lock a competing prediction on the same trial and retest revisions after misses.

## Five Things TrueIntent Does For You

| Everyday Pre-Launch Problem | How TrueIntent Helps | What You Get Out |
| :--- | :--- | :--- |
| **1. Unsure between two headlines, offers, or posters** | Blindly swaps order (A vs. B) across simulated shoppers while hiding backend formulas and secret discounts | Direction of preference, **exact shopper hesitations**, and a 1-round "what-if" follow-up to test concrete remedies |
| **2. Afraid a promo banner triggers complaints or returns** | **Zero-LLM instant scan**: compares shopper-facing copy/prices against true net price, hidden thresholds, and extra fees | `0–100` risk score, 5 deterministic rule checks, and a **copyable compliance checklist** (optional isolated AI shopper re-check) |
| **3. Losing shoppers when listed beside competitors** | Displays 2–6 products together with a **"None / Walk away"** escape choice while hiding "our product" labels and rotating shelf order | Weighted choice shares, **which competitor took which segment and why**, plus walk-away rate and slot-bias check |
| **4. Testing new concepts or finding where price gets too high** | Tests 2–6 ladder prices to find steep drop-offs, runs 4-question Van Westendorp pricing, or compares 2–6 new concepts | Steepest price cliff, acceptable price range (`PMC–PME`, `OPP`, `IDP`), and ranked concept strengths and barriers |
| **5. Multi-step App purchase flows lose users before checkout** | **Phone QR sync for screen recordings, multi-shots, or scrolling long screenshots** (`v0.8.0`), running an **anti-spoiler step-by-step funnel** | Step-by-step retention curve, **top drop-off step**, SKU/checkout **price shock curve**, friction tags, and A/B journey compare |

---

## Three Ways to Start in 3 Minutes

### Option 1: Web Workbench (Includes Instant Zero-LLM Check & Phone QR Sync)

**One-Command Docker Setup:**

```bash
git clone https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
docker compose up --build
```

Open `http://127.0.0.1:8000` in your browser. You can inspect bundled demo comparisons or run the **Zero-LLM Promo Compliance Scan** right away without configuring an LLM (use `-Lan` on Windows to allow phone QR uploads over your local Wi-Fi).

<details>
<summary>Local Source Setup (Windows / macOS / Linux; Python 3.11+ &amp; Node 20+)</summary>

```bash
# macOS / Linux (0.0.0.0 allows phone QR upload over your local Wi-Fi)
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install && npm run build)
PYTHONPATH=backend uvicorn trueintent.api:app --host 0.0.0.0 --port 8000
```

```powershell
# Windows PowerShell (add -Lan so phones on the same Wi-Fi can scan QR to upload App recordings)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend; npm install; npm run build; cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-trueintent.ps1 -Lan
```

</details>

### Option 2: Chrome / Edge Side Panel (6 Tabs · Full v0.8.0 Parity)

Visit any JD, Tmall, Amazon, or content page and click **Grab Current Page** to capture an above-the-fold screenshot, carousel images, and price/coupon banners across **6 scenario tabs** matching the Agent Plugin and Web Workbench:

- **A/B Rewrite** &amp; **Shelf Comparison (2–6 SKUs)**: Compare page copy rewrites or pull multiple competitor pages into a rotated shelf pool;
- **Compliance Pre-Check (Zero-LLM)** &amp; **Pricing Probe (Van Westendorp / Price Ladder)**: Instant 0-token rule screening plus WTP band and demand-cliff probes;
- **App / Multi-Step Journey (Single &amp; Cross-Platform A vs B)**: Append the active tab step-by-step, scan a LAN phone QR code, upload screen recordings or long scrolling screenshots, and set independent platforms and truth ledgers for A and B;
- **Zero-API Host Blind Judging**: Export any tab into truth-isolated blind prompts (supporting multi-round `journey_funnel`), paste JSON answers from any AI, and aggregate exact ESS and funnel metrics.

See [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md) for setup details.

### Option 3: AI Agent Skill & 24-Tool MCP Server (Claude Code, Cursor, Antigravity)

Use everyday plain language directly inside your AI coding/agent client with zero frontend build. **No local model server or external LLM API key is required either**: **Zero-API Host-Agent Blind Judging Mode** supports all 7 scenarios (including step-round anti-spoiler **`journey_funnel` with local screenshot `image_paths`**), letting your host agent evaluate isolated blind prompts with its own built-in model before TrueIntent computes Kish ESS, position-bias audits, and retention/pricing curves:

> **Example Prompts You Can Copy:**
> - *"Slice this scrolling App screenshot `long.png` with TrueIntent, then run Zero-API Host-Agent Blind Judging (`journey_funnel`) step by step without spoilers to see where 6 shoppers drop off."*
> - *"I have no external LLM API key configured—run TrueIntent in Zero-API Host-Agent Blind Judging mode using your own model to compare these two ¥2,999 AC offer drafts and summarize purchase barriers."*
> - *"Put our ¥2,699 AC next to 3 competitors on a rotated shelf with a walk-away option and show who steals our shoppers."*
> - *"Run a zero-LLM TrueIntent compliance scan on this banner claiming ¥2,499 free-for-all installation when the real net price is ¥2,999 with regional trade-in and extra high-altitude fees."*

- **Official Plugin Bundle (Antigravity / Claude Code)**: [`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json) (includes `mcp_config.json`, [plain-language routing Skill](.agents/plugins/trueintent/skills/trueintent/SKILL.md), and [10 scientific honesty rules](.agents/plugins/trueintent/rules/AGENTS.md)).
- **Standalone Agent Skill**: [`.agents/skills/trueintent/`](.agents/skills/trueintent/SKILL.md).

<details>
<summary>Generic MCP Client JSON Configuration (Cursor / Claude Desktop / Cherry Studio)</summary>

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

On Windows, point `command` to `C:\path\to\TrueIntent\.venv\Scripts\python.exe`.

</details>

---

## Connecting a Model Made Simple

Open **Model Settings** in the top bar. You only need a chat endpoint and model name (API keys stay strictly in browser/process memory and are never persisted):

- **Free Local Models (LM Studio / Ollama)**: Click **Auto-Detect Local** to fill local endpoints automatically (use `http://host.docker.internal:1234/v1` when running inside Docker).
- **One-Click Cloud Presets**: Quick-fill buttons for **DeepSeek**, **SiliconFlow**, and **OpenAI** are built right into the settings drawer.
- **No Embedding Server Needed to Start**: Leave the embedding field blank to use zero-embedding fine-grained scoring (`0–100` + `1–5`). Only configure `bge-m3` or `Qwen3-Embedding` if you specifically want Chinese semantic similarity scoring (avoid English-biased embeddings like `nomic-embed-text-v1.5` for Chinese text).

---

## Why Not Just Ask a Chatbot Directly

Asking a general chatbot "which headline converts better" fails in four predictable ways that TrueIntent explicitly guards against:

1. **No Spoiling the Answer (Truth Isolation)**: Shopper-facing text and backend promo math are physically separated so simulated shoppers cannot pretend they understood an ambiguous discount banner.
2. **Position checks**. Panels of up to 12 people evaluate both orders per person. Larger panels alternate order within segments, with one call per person. Incomplete judgments or unbalanced segment weights limit interpretation to descriptive results.
3. **No Polite Fake High Scores (Walk-Away Option & Refusal Gating)**: Shoppers can explicitly choose `"none"`, and explicit budget/trust rejections are prevented from scoring high just because the copy sounded polite.
4. **No Mistaking Simulation Noise for Lift (ESS & Noise Band)**: Prompts from 12 simulated runs do not carry the statistical power of 12 independent humans; TrueIntent computes Kish ESS and flags results inside the noise band.

---

## Grounding with Real Historical Data

If your team already has historical A/B results, settlements, and post-pay refund logs, switch to **Business Calibration** (`真实数据校准`):

- **Leak-Free Grouped Splits**: Splits strictly by `experiment`, unseen `sku`, or `time`. Even with only 20–40 historical A/B tests, **Grouped K-Fold OOF + Cross-Conformal** intervals prevent small-sample variance explosions and degenerate `[0, 1]` intervals.
- **Optimize Net Conversion & Net Margin, Not Gross Traps**: In high-refund categories like appliances, optimizing gross paid rate can pick hype variants that lose money to returns. Training directly on `net_paid_rate` aligns decisions with net paid conversion and ITT net contribution profit per 100 assigned users.
- **Immutable SHA-256 Pre-Launch Locks**: Freeze forecasts before rollout and independently rescore them once real outcomes arrive.
- Bundled synthetic demo CSVs: [training](examples/open-source-synthetic-business-demo.csv) · [forecast inputs](examples/synthetic-business-demo-prediction.csv) · [outcomes](examples/synthetic-business-demo-outcomes.csv).

---

## Reproducible Public Benchmarks

All benchmarks use public datasets or reproducible local controls with zero proprietary data (full index in [`docs/experiment-results.md`](docs/experiment-results.md) and [`reports/v1-public-empirical-benchmarks.md`](reports/v1-public-empirical-benchmarks.md)). We report exactly what works and where zero-shot simulation falls short.

<details>
<summary>Expand Full Empirical Results (Upworthy Retest, Small-Sample OOF, Alibaba CASCADE NetCVR, Twin-2K-500 &amp; Chinese Embeddings)</summary>

### 1. Upworthy Decision-Validity Retest (Part C + Part A, v0.6.1)

> **Part C** re-analyzes 2,634 existing `qwen3.8-27b` calls across 439 `exploratory.csv` holdout pairs; **Part A** freezes 100 strictly disjoint `confirmatory.csv` pairs (`35/35/15/15` from a 4,073-pair pool; 40 batches / 400 zero-tool blind agent judgments) comparing monadic scales, counterbalanced pairwise judging, and TF-IDF (full report in [`reports/v061-upworthy-decision-validity-retest.md`](reports/v061-upworthy-decision-validity-retest.md)).

| Arm (Part A Confirmatory Blind Retest) | Significant $z \ge 1.96$ (70) | 95% CI | Macro Regret (pp) | Tie Rate | Pop-Reweighted (4,073) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **EB Oracle Ceiling** | **98.94%** | — | **0.0073** | — | **81.75%** |
| Confirmatory TF-IDF + Logistic | 62.86% | `[51.4%, 74.3%]` | **0.2811** | 0% | **52.46%** |
| Monadic 1–5 Discrete | 57.86% (fails >50% gate) | `[48.6%, 67.1%]` | 0.3546 | **35.7%** | 47.80% |
| Monadic 0–100 Fine Scale | 62.86% | `[50.7%, 73.6%]` | 0.3128 | 2.9% | 46.45% |
| **Dual Counterbalanced Pairwise (`neither`)** | **68.57%** (passes gate) | **`[58.6%, 77.9%]`** | 0.2907 | 8.6% | 48.67% |
| **Dual Counterbalanced + Score Tiebreak** | **67.86%** | `[57.1%, 77.9%]` | 0.2961 | 7.1% | **50.75%** |

- **Takeaway**: Counterbalanced pairwise reaches `68.57%` on significant pairs (`+10.71 pp`, 95% CI `[+0.71, +20.71]` over 1–5 discrete monadic) and shows no detectable overall first-position bias in that experiment (`49.46%`, $p=0.942$), yet **does not significantly beat local TF-IDF** (`[-8.57, +20.02]`), and OOF AI-feature increments cross zero (`[-0.000048, +0.000308]`). Use TrueIntent for **pre-launch screening and friction audits**, not replacing live A/B tests.

### 2. Small-Sample Grouped OOF Interval Coverage (Upworthy Confirmatory, 200-Exp Holdout / 1.44M Impressions)

| Train Size | Method | Holdout Log Loss ↓ | Estimation SD ↓ | ECE ↓ | 90% Coverage | 90% Width |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **G=20** | Naive pooled mean + empirical quantile interval | **0.062244** | **0.000099** | 0.001323 | 85.8% (under) | 0.0241 |
| **G=20** | Legacy Triple-Split CatBoost + Platt | 0.065199 | 0.003377 | 0.004922 | 100% (degenerate [0,1]) | 1.0000 |
| **G=20** | `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062299 | 0.000141 | **0.001229** | **96.5%** | 0.0365 |
| **G=30** | Naive pooled mean + empirical quantile interval | **0.062292** | **0.000192** | 0.001531 | 88.0% (under) | 0.0280 |
| **G=30** | `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062421 | 0.000362 | 0.001738 | **94.5%** | 0.0322 |
| **G=40** | Naive pooled mean + empirical quantile interval | **0.062203** | **0.000052** | **0.001131** | 86.7% (under) | 0.0241 |
| **G=40** | `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062282 | 0.000170 | 0.001194 | **91.8%** | 0.0265 |

- **Takeaway**: Grouped OOF + Cross-Conformal restores near-nominal 90% coverage without collapsing to `[0, 1]`; with near-zero-signal surface features, point predictions do not beat the pooled mean.

### 3. High-Refund Real Taobao Stream (`alimamaTech/CASCADE`, 64,536 Clicks, 51.10% Refund Rate)

| Model (Scored on True NetCVR = `1.055%` Held Out) | Net Log Loss ↓ | Net ECE ↓ | Mean Pred |
| :--- | :---: | :---: | :---: |
| *Reference: gross-target CatBoost + Platt (mismatch)* | *0.094252* | *0.053093* | *6.364% (~6× high)* |
| **Net-target historical mean (fair baseline)** | **0.059613** | 0.005507 | 1.606% |
| Net-target Logistic + OOF Platt (single tower) | 0.059379 | 0.004347 | 1.490% |
| Net-target CatBoost + OOF Platt (single tower) | 0.059419 | 0.005096 | 1.565% |
| Net-target `PairwiseDeltaGLM` + OOF Platt | 0.059528 | 0.005487 | 1.604% |
| Two-tower `CascadedNetCVRModel` + OOF Platt | 0.059642 | 0.004303 | 1.485% |

- **Takeaway**: Scoring NetCVR with a gross-CVR model overestimates ~6x, establishing why `net_paid_rate` must be the training target; the two-tower architecture shows no significant gain over single-tower baselines here (paired CI crosses zero).

### 4. Additional Empirical Reports

- **Twin-2K-500 (5-Point Fidelity & 40 Priced Items)**: `BGE-M3 SSR` achieves KS `0.8378` / Wasserstein `0.3647` on 5-point survey distributions, while 40-item zero-shot pricing correlation is `ρ ≈ -0.10`, proving uncalibrated zero-shot simulation cannot replace real conversion outcomes ([Report](reports/开源案例-Twin2K500真人五级意向分布复现.md)).
- **Upworthy Ablations, REES46, Hillstrom RCT & Session Benchmarks**: Calibration and baseline verification ([Upworthy](reports/开源案例-Upworthy真实AB文案AI特征消融.md), [60-Exp Replay](reports/release-041-validation.md), [REES46](reports/REES46-电子家电事件转化基线.md), [Hillstrom](reports/Hillstrom-首轮评测.md)).
- **Chinese Embeddings & 24-Persona A/A**: Fixes `nomic-embed-text-v1.5` polarity collapse (`cos=0.9468`) with `bge-m3` + `hybrid_gated` gating ([Audit](reports/SSR-中文测量失真根因诊断.md), [Benchmark](reports/中文向量模型-SSR压测横评.md), [24-Persona A/A](reports/BGE-M3中文控制与大面板实测报告.md)).

</details>

---

## Tools and API Reference

<details>
<summary>Expand All 24 MCP Tools, REST Endpoints, Tests, Repository Structure &amp; Roadmap</summary>

### 1. All 24 MCP Tools (`PYTHONPATH=backend python -m trueintent.mcp_server`)

| Category | Tool Name | Purpose |
| :--- | :--- | :--- |
| **Zero-API Host Judging (2)** | `trueintent_prepare_host_judging` | **v0.7.1 / v0.8.0**: Compile truth-isolated, blind-masked (`方案甲`/`方案乙`, hidden `is_self`), slot-rotated prompts (with local `image_paths` & step-round `journey_funnel`) across all 7 scenarios |
| | `trueintent_aggregate_host_judging` | **v0.7.1 / v0.8.0**: Replay host-agent blind JSON verdicts (FIFO `prompt_hash` or step-round memory progression) into Kish ESS, position-bias audit, App funnel & pricing statistics |
| **Mobile Capture & App Journey (3)** | `trueintent_slice_long_screenshot` | **v0.8.0**: Zero-LLM mobile long-screenshot slicer with 12% overlap storing ordered screens in material DB |
| | `trueintent_evaluate_app_journey` | **v0.8.0**: N-step anti-spoiler App purchase journey simulation (step `k` + prior memory only, halts on `"abandon"`) with step drop-off funnel & price shock curve |
| | `trueintent_compare_app_journeys` | **v0.8.0**: Cross-platform/cross-version A/B App journey comparison with independent platforms & `ground_truth_ledger`, step retention curves & completion delta |
| **Scenarios & Personas (4)** | `trueintent_list_anchor_packs` | List all 8 Chinese SSR anchor packs (including `appliance_3d_zh_v1`) |
| | `trueintent_generate_personas` | Generate stratified, audited personas (instant offline template or LLM) |
| | `trueintent_validate_personas` | Audit persona panels for budget contradictions, duplicates, and diversity |
| | `trueintent_ground_personas_from_logs` | Invert grounded 5D personas from funnel clusters + 90-day Q&A/review pain points |
| **Screening & Audits (10)** | `trueintent_compare_shelf` | **v0.7.0**: Competitor shelf comparison (2–6 items + `"none"`), hidden `is_self`/ID, slot rotation, ESS & loss reasons |
| | `trueintent_scan_promo_compliance` | **v0.7.0**: Promo anti-misleading scan (0-LLM 5-rule diagnostics + checklist + optional isolated LLM re-check) |
| | `trueintent_test_concept_pricing` | **v0.7.0**: Concept & pricing probe (`price_ladder` cliff, `van_westendorp` PMC–PME/OPP/IDP, `concept_compare`) |
| | `trueintent_audit_stimulus_comprehension` | Physically isolated stimulus-vs-truth audit (`price_unknown_rate`, optimism bias, condition miss rate) |
| | `trueintent_evaluate_pdp_sequence` | 2–10 slot progressive PDP bounce gate + adjacent visual cosine redundancy (`> 0.88`) check |
| | `trueintent_compare_offers` | Multi-variant simulation with truth isolation, `counterbalanced_pairwise`, early stopping, VLM, cache & committee |
| | `trueintent_followup_hesitant` | 1-round What-if probe on the 3–5 lowest-scoring/hesitant personas |
| | `trueintent_cache_status` | Inspect or clear the SQLite content-hash LLM & embedding cache |
| | `trueintent_uncertainty_calibration` | Check ESS intra-model correlation calibration state |
| | `trueintent_optimize_ssr_temperature` | Grid-search optimal SSR temperature against held-out human distributions |
| **Business & NetCVR (5)** | `trueintent_import_business_data` | Validate & ingest CSV/XLSX/JSON/Parquet datasets (incl. refund/NetCVR/cost columns) with SHA-256 fingerprint |
| | `trueintent_list_business_imports` | List imported business dataset batches |
| | `trueintent_train_business_model` | Leak-free grouped holdout training (Grouped OOF + Cross-Conformal + `PairwiseDeltaGLM` + `CascadedNetCVRModel`) |
| | `trueintent_freeze_business_forecast` | Score pre-launch candidates and freeze an immutable SHA-256 forecast package |
| | `trueintent_reconcile_business_forecast` | Independently rescore frozen forecasts against actual outcomes (Log Loss, ECE, ITT 3-layer Gross/NetCVR & profit regret) |

Full parameter specs: [`.agents/skills/trueintent/references/tools-v0.8.md`](.agents/skills/trueintent/references/tools-v0.8.md).

### 2. Core REST Endpoints & Local Verification

- **Mobile Ingest & App Journey**: `POST /api/materials/slice-long` · `POST /api/materials/dedup-sequence` · `POST /api/materials/ingest-video` · `POST /api/mobile-capture/sessions` · `POST /api/journey/evaluate` · `POST /api/journey/compare`
- **Zero-API Host Judging**: `POST /api/host-judging/prepare` · `POST /api/host-judging/aggregate`
- **Pre-Launch Screening**: `POST /api/shelf/compare` · `POST /api/compliance/scan` · `POST /api/concept-pricing/evaluate` · `POST /api/experiments`
- **Audits / PDP / Personas**: `POST /api/comprehension/audit` · `POST /api/pdp-sequence/evaluate` · `POST /api/personas/ground` · `POST /api/personas/generate` · `POST /api/personas/validate` · `POST /api/materials/upload`
- **Business Calibration**: `POST /api/business-data/imports` · `POST /api/business-models/train` · `POST /api/business-forecasts` · `POST /api/business-forecasts/{id}/reconciliations`

```bash
# Backend fast regression suite (221 passed)
PYTHONPATH=backend python -m pytest backend/tests -m "not slow" -q

# Frontend type-check & production build
(cd frontend && npm run build)
```

### 3. Repository Structure & Roadmap (`v0.8.0 → v1.0.0`)

```text
TrueIntent/
├── backend/trueintent/          # Core engines (journey_funnel, mobile_ingest, qr_svg, host_judging, shelf_comparison, etc.) & 24-tool mcp_server.py
├── frontend/src/                # React 19 + TypeScript 5-scenario workbench & QR upload (App, JourneyStudio, MobileCapturePage, ShelfStudio, ComplianceStudio, ConceptPricingStudio)
├── .agents/                     # Official v0.8.0 plugin bundle & standalone Agent Skill
├── extensions/chrome-sidebar/   # Chrome / Edge Manifest V3 6-tab full-parity sidebar (v0.8.0)
├── scripts/ & examples/         # Quickstart scripts (-Lan QR mode), benchmark reproductions & demo CSVs
└── docs/ & reports/             # Engineering logs, benchmark index & reproducible reports
```

- **`v0.8.0` (Current)**: Added **Mobile App Purchase Journey Funnel (`journey_funnel`) & Phone QR Capture**: zero-dep pure-Python QR SVG generator, LAN `-Lan` startup flag, browser `<video>`+`<canvas>` frame extractor + perceptual keyframe dedup, scrolling long-screenshot slicer, N-step anti-spoiler state machine, price-shock curve, cross-platform A/B journey compare, step-round `image_paths` support in `host_agent_zero_api`, and **full 6-tab Chrome / Edge sidebar parity with the Agent plugin**.
- **`v0.7.1`**: Added **Zero-API Host-Agent Blind Judging Mode** (`trueintent_prepare_host_judging` + `trueintent_aggregate_host_judging`, plus `POST /api/host-judging/*`) allowing Codex, Claude Code, Antigravity, and MCP hosts to judge isolated blind tasks with their own built-in model.
- **`v0.7.0`**: 4-scenario Web workbench + API + MCP/Skill + 3-tab Chrome extension + plain-language UX & documentation overhaul.
- **`v0.6.1`**: Added naive baselines, corrected empirical claims, and enabled automatic stimulus/truth isolation.
- **Formal `v1.0.0` Gate**: Requires **15–25 SHA-256 pre-launch frozen prospective enterprise A/B tests** passing real business reconciliation on NetCVR and ITT net contribution profit regret (`prospectively_validated`).

</details>

---

## License and Commercial Authorization

- Source code is licensed under the [**PolyForm Noncommercial License 1.0.0**](LICENSE) (Source-Available, Noncommercial; see [`NOTICE`](NOTICE)):
  - ✅ **Permitted for free**: personal study, academic research, educational institutions, charitable/noncommercial organizations, and community contributions;
  - ❌ **Commercial use prohibited without authorization**: any commercial use—including internal enterprise production use, commercial SaaS/API hosting, paid extensions, or client consulting delivery—requires a separate written commercial license from the author.
- **Commercial Licensing Contact**: `suncityldp@icloud.com`
- `data/` is excluded via `.gitignore`: **no restricted third-party raw datasets are redistributed** in this repository.
- When deploying with commercial authorization on proprietary business data, run locally in an isolated environment and follow the data privacy and anti-leakage guidelines in [`CONTRIBUTING.md`](CONTRIBUTING.md).

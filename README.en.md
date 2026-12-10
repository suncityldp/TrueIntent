# TrueIntent (真意)

![TrueIntent banner. A simulated panel compares two offers for the same air conditioner, with amber and jade light tracing purchase intent.](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>AI Consumer Perception Auditing, Counterbalanced SSR Simulation &amp; NetCVR Calibration Workbench · Source-available for noncommercial use</strong><br/>
  <sub>Web Workbench · 16-Tool Zero-Dependency MCP Server · Official Agent Skill &amp; Plugin (v0.6.1) · Chrome Visual Side Panel Extension · Docker Ready</sub>
</p>

<p align="center">
  <a href="README.md">简体中文</a> | <strong>English</strong>
</p>

<p align="center">
  <img alt="Version: v0.6.1" src="https://img.shields.io/badge/Version-v0.6.1-blue.svg" />
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 16" src="https://img.shields.io/badge/MCP%20Tools-16-orange.svg" />
  <img alt="Fast Regression: 206 Passed" src="https://img.shields.io/badge/Tests-206%20Passed-brightgreen.svg" />
</p>

<p align="center">
  <a href="#why-trueintent">Why TrueIntent</a> ·
  <a href="#architecture--six-core-engines">Architecture</a> ·
  <a href="#reproducible-public-empirical-benchmarks">Benchmarks</a> ·
  <a href="#1-web-workbench-deployment--walkthrough">Web Setup</a> ·
  <a href="#2-ai-agent-skill--16-tool-mcp-plugin">Skill &amp; MCP</a> ·
  <a href="#3-chrome--edge-visual-side-panel-extension">Extension</a> ·
  <a href="#rest-api--cli-quick-reference">API &amp; CLI</a> ·
  <a href="#license--commercial-authorization">License</a>
</p>

**TrueIntent** is an experimentation, perception-auditing, and conversion-calibration workbench built for e-commerce and growth teams. Its core engineering principle is to **strictly separate engineering validity, methodological validity, and business validity**: the first half exposes copy, pricing, and visual friction using truth-isolated audits, double-blind counterbalanced pairwise simulation, hybrid-gated SSR, and progressive PDP media analysis; the second half grounds AI signals in real outcomes through leak-free grouped holdouts, Grouped K-Fold OOF + Cross-Conformal calibration, Two-Tower Cascaded NetCVR, and SHA-256 frozen pre-launch reconciliation.

> **Scientific Honesty Statement**: Uncalibrated LLM consumer simulation is strictly for **exploratory screening, price/condition misreading audits, and barrier diagnosis**—it must **never** be equated to real-world CTR, paid CVR, NetCVR, or causal uplift. TrueIntent enforces **Simulation Effective Sample Size (ESS)**, pairwise position-bias audits, and simulation noise bands. The Upworthy Part C (439-pair) + Part A (100-pair) decision-validity retest is now complete: on significant pairs, counterbalanced pairwise reaches `68.57%` (clearing `50%` and beating 1–5 discrete monadic by `+10.71 pp`), but **does not significantly beat a local TF-IDF baseline** and OOF AI-feature increments cross zero; Twin-2K-500 confirms 5-point survey fidelity (`KS=0.84`) while showing `ρ ≈ -0.10` on zero-shot product pricing; Upworthy OOF and Alibaba CASCADE establish pipeline correctness and NetCVR target necessity, not model lift (see [corrected benchmarks](reports/v1-public-empirical-benchmarks.md) and the [Upworthy validity retest](reports/v061-upworthy-decision-validity-retest.md)). Enterprise prospective business validity remains `exploratory`.

---

## Why TrueIntent?

Running naive LLM "synthetic consumers" on real e-commerce offers routinely breaks on **five hidden engineering failure modes**. TrueIntent `v0.6.0` addresses each with auditable controls:

| Failure Mode | What Goes Wrong in Naive Setups | TrueIntent `v0.6.0` Engineering Control |
| :--- | :--- | :--- |
| **1. Ground-Truth Prompt Leakage** | Feeding backend coupon formulas or real net prices into the persona prompt makes the LLM pretend it understood an unclear page | **Physical Stimulus / Ground-Truth Isolation (`VisibleStimulus` vs. `GroundTruthLedger`)**: quantifies `price_unknown_rate`, `price_optimism_bias`, `condition_miss_rate`, and high-refund risk alerts |
| **2. Polite-Refusal Trap & Polarity Collapse** | A persona praises the copy while refusing to buy, yet pure SSR scores it high; English-biased embeddings collapse Chinese L1/L5 polarity (`cos ≈ 0.95`) | **`hybrid_gated` scoring** defeats `lexical_positivity_trap` + **polar-cosine / monotonicity audit** + embedding-free `direct_likert` auto-fallback |
| **3. Position Bias & Small-Panel Noise** | Listing Variant A first biases LLM judges; 3-persona single runs mistake sampling jitter for real lift | **`counterbalanced_pairwise`** (double-blind `方案甲/方案乙/neither`, automatic AB/BA order swap, `position_bias_audit`) + **anytime-valid early stopping** + **ESS** & cross-endpoint committee |
| **4. Small-Sample Calibration Explosion** | With only 20–40 historical A/B tests, naive train/cal/interval triple splits starve the estimator and collapse 90% intervals to `[0, 1]` | **Grouped K-Fold OOF + Cross-Conformal** lifts sample utilization from `41.7%` to `75%–80%`, routing $G < 80$ to the strongly shrunk **`PairwiseDeltaGLM`**; 90% interval coverage recovers to `91.8%–96.5%` on Upworthy (note: with near-zero-signal features its point predictions do not beat the pooled mean) |
| **5. Gross vs. NetCVR Inversion Under High Refunds** | In high-refund categories (appliances, apparel), optimizing gross paid CVR picks variants that trigger post-pay returns and lose margin | **Net-conversion training target (`net_paid_rate`)** + optional two-tower `CascadedNetCVRModel` ($f_{\text{CVR}} \times (1 - f_{\text{RFR}})$; no gain over single tower on CASCADE) + **ITT 3-layer Gross/NetCVR & Net Contribution Profit regret per 100 assigned users** |

### Comparison with Pure Simulation Libraries

| Capability | Typical Simulation Libraries / Skills (`TinyTroupe`, `EDSL`, `PyMC SSR`) | **TrueIntent v0.6.0** |
| :--- | :--- | :--- |
| **Lifecycle Scope** | First half only: synthetic focus groups & surveys | **End-to-end**: isolated perception audit + counterbalanced screening + **Grouped OOF & Cascaded NetCVR calibration & profit reconciliation** |
| **Chinese SSR Guardrails** | English-centric; vulnerable to polarity collapse & polite refusals | **8 Chinese scenario anchor packs** (incl. 3D appliance), `hybrid_gated` gating, temperature grid-search & Direct Likert fallback |
| **Anti-Hallucination & Auditability** | Prompt-only constraints; no pre-launch lock | Truth isolation + fact-checked copy rewrites + **SHA-256 frozen forecasts & independent rescoring** + randomized assignment audit |
| **Distribution & UX** | Python-only developer scripts | **Web Workbench + Docker + 16-Tool Zero-Dep MCP/Skill Plugin + Chrome Visual Capture Side Panel** |

---

## Architecture & Six Core Engines

```mermaid
flowchart LR
  subgraph S1["First Half: Perception Audits & Robust Simulation"]
    A["Personas & Stimuli<br/>Log/Q&A Persona Inversion / Logic Audit<br/>Truth-Isolated Stimuli / 2–10 Slot PDP Media"] --> B["Core Simulation Engine<br/>Counterbalanced Pairwise + Early Stopping<br/>Hybrid Gated + 3D Orthogonal Appliance SSR<br/>VLM Vision / Hash Cache / Committee"]
    B --> C["Diagnosis & Follow-up<br/>ESS / Position-Bias Audit<br/>1-Round What-if Probes / Fact-Checked Rewrites"]
  end

  subgraph S2["Second Half: Anti-Leakage Calibration & Profit Loop"]
    D["Business Modeling & NetCVR<br/>Grouped Holdouts (Experiment / SKU / Time)<br/>Grouped OOF + Cross-Conformal<br/>PairwiseDeltaGLM / Two-Tower Cascaded NetCVR"] --> E["Pre-Launch Lock & Independent Rescoring<br/>SHA-256 Immutable Forecast Package<br/>ITT 3-Layer Gross/NetCVR & Profit Regret<br/>Preregistered PASS / FAIL / INCONCLUSIVE"]
  end

  subgraph S3["Lightweight Ecosystem & Public Benchmarks"]
    F["16-Tool Zero-Dep MCP Server<br/>Official Plugin & Standalone Skill<br/>Chrome Viewport + Carousel Capture Sidebar"]
    G["12 Public Empirical Benchmarks<br/>Upworthy Part C+A / OOF / Alibaba CASCADE<br/>Twin-2K-500 / REES46 / Hillstrom"]
  end

  C -->|"Export Pre-Launch SSR / Audit / 3D Features"| D
  F --> A
  F --> D
  G --> D
```

### Six Core Engines (`v0.6.0`)

1. **Stimulus / Ground-Truth Physical Isolation & Comprehension Audit (`comprehension_audit.py`)**
   - Strictly separates consumer-visible copy/visuals (`VisibleStimulus`) from backend pricing and promo rules (`GroundTruthLedger`).
   - Outputs `price_unknown_rate`, `price_optimism_bias`, `condition_miss_rate`, and high-refund risk warnings when shoppers overestimate effective discounts.
2. **Counterbalanced Pairwise Judging, Early Stopping & Hybrid Gated 3D SSR (`runner.py`, `ssr.py`, `uncertainty.py`)**
   - `counterbalanced_pairwise` masks variants as `方案甲 / 方案乙 / neither`, runs dual-pass AB/BA swaps for small panels ($N \le 12$) or stratified 50/50 swaps for larger panels, and reports `position_bias_audit`.
   - Anytime-valid confidence sequences (`early_stopping=True`) terminate early on `fast_high_confidence` winners or `futility_equivalent` ties to save tokens.
   - `hybrid_gated` prevents polite refusals from inflating SSR; `appliance_3d_zh_v1` projects responses onto **Value-for-Money × Urgency × Fulfillment Trust** with zero extra chat calls.
3. **Progressive PDP Media Sequence Audit & Log-Grounded Persona Inversion (`pdp_sequence.py`, `persona_grounding.py`)**
   - **PDP Sequence Audit**: evaluates 2–10 media slots via a two-stage above-the-fold bounce gate (saving Stage 2 VLM tokens), flags adjacent-slot visual cosine redundancy (`> 0.88`), and verifies top-3 proof slots (`video_keyframe` / `spec_card`) for appliances.
   - **Log-Grounded Persona Inversion**: ingests anonymized clickstream funnel clusters + 90-day Q&A/review pain points, strips instant-bounce noise, and derives 5D behavioral parameters with realistic `verification_checklist` concerns.
4. **Four-Workspace Web UI & Resumable Run Engine (`frontend/src/`, `storage.py`)**
   - **Offer Studio**: 3 appliance presets, 4 audience templates (including a 24-persona stratified Chinese appliance panel, cap 100), cross-industry persona factory & validator, IPF raking, 8 pluggable anchor packs, structured promo quoting, fact-checked rewrites, cross-endpoint committee, VLM vision, and 1-round What-if probes.
   - **Run History**: per-record persisted jobs (1–8 concurrency, cancel, checkpoint resume, failed-item retry, zero-call SSR replay), SHA-256 snapshot locks, and versioned outcome tracking.
   - **Business Modeling**: CSV/XLSX/JSON/Parquet ingestion, `oof_adaptive` & `net_paid_rate` selectors, sample-size guardrail banners, frozen forecast packaging, and ITT 3-layer NetCVR/profit regret reconciliation tables.
   - **Benchmarks & Diagnostics**: unified dashboard for public empirical benchmarks and Chinese SSR embedding diagnostics.
5. **Grouped OOF Calibration, Two-Tower Cascaded NetCVR & ITT Profit Regret (`business_training.py`, `business_estimators.py`, `business_reconcile.py`)**
   - Strict anti-leakage grouping by `experiment`, unseen `sku`, or `time`.
   - Grouped K-Fold OOF Platt/Isotonic calibration + Cross-Conformal finite-sample intervals; small-sample adaptive routing (`PairwiseDeltaGLM` with Empirical Bayes segment baselines for $G < 80$).
   - Automatic Two-Tower `CascadedNetCVRModel` when refund columns (`refunded_orders` / `net_paid_users`) exist, paired with ITT Gross CVR, NetCVR, and Net Contribution Profit per 100 assigned users.
6. **Lightweight Ecosystem: 16-Tool Zero-Dep MCP + Official Plugin/Skill + Chrome Visual Sidebar**
   - Standard-library-only JSON-RPC 2.0 stdio MCP server for Claude Code, Cursor, Antigravity, Windsurf, and Cherry Studio—no frontend build or web server required.
   - Manifest V3 Chrome/Edge side panel captures live viewport screenshots for VLM upload and scrapes JD/Tmall/Amazon carousel slots and price/coupon overlays.

---

## Reproducible Public Empirical Benchmarks

All empirical results use **public open-source datasets or reproducible local controls** with zero proprietary business data (full index in [`docs/experiment-results.md`](docs/experiment-results.md) and [`reports/v1-public-empirical-benchmarks.md`](reports/v1-public-empirical-benchmarks.md)).

### Highlight 1: Small-Sample Grouped OOF Interval Coverage (Upworthy Confirmatory — v0.6.1 corrected)

> Frozen **200 independent randomized A/B experiments (1,441,820 impressions)** as a fixed unseen holdout, evaluated across 12 independent small-sample draws of $G \in \{20, 30, 40\}$ (`scripts/run_v1_upworthy_fixed_holdout_variance.py`). Features are only headline word count / question mark / digit flags (near-zero signal); **no AI simulation features are involved**.

| Train Size | Method | Holdout Log Loss ↓ | Estimation SD ↓ | ECE ↓ | 90% Coverage | 90% Width |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **G=20** | Naive pooled mean + empirical quantile interval (baseline) | **0.062244** | **0.000099** | 0.001323 | 85.8% (under) | 0.0241 |
| **G=20** | v0.4.1 Triple-Split CatBoost + Platt | 0.065199 | 0.003377 | 0.004922 | 100% (degenerate [0,1]) | 1.0000 |
| **G=20** | v0.6 `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062299 | 0.000141 | **0.001229** | **96.5%** | 0.0365 |
| **G=30** | Naive pooled mean + empirical quantile interval (baseline) | **0.062292** | **0.000192** | 0.001531 | 88.0% (under) | 0.0280 |
| **G=30** | v0.4.1 Triple-Split CatBoost + Platt | 0.062999 | 0.000609 | 0.002670 | 100% (degenerate) | 1.0000 |
| **G=30** | v0.6 `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062421 | 0.000362 | 0.001738 | **94.5%** | 0.0322 |
| **G=40** | Naive pooled mean + empirical quantile interval (baseline) | **0.062203** | **0.000052** | **0.001131** | 86.7% (under) | 0.0241 |
| **G=40** | v0.4.1 Triple-Split CatBoost + Platt | 0.063435 | 0.001620 | 0.003830 | 100% (degenerate) | 1.0000 |
| **G=40** | v0.6 `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062282 | 0.000170 | 0.001194 | **91.8%** | 0.0265 |

**Conclusion**: the v0.6 pipeline fixes the legacy small-sample interval collapse and delivers near-nominal 90% coverage (the naive interval under-covers). With near-zero-signal features, however, **no model beats the pooled mean on point prediction**. The v0.6.0 claim of "-64.6% to -99.8% Log Loss variance" is withdrawn.

### Highlight 2: High-Refund Real Taobao Stream NetCVR (Alibaba / Alimama CASCADE, WWW 2026 — v0.6.1 corrected)

> Streamed from Hugging Face `alimamaTech/CASCADE` (Apache-2.0) across 4 days: **64,536 real clicks**, `6.79%` gross pay rate, **`51.10%` post-pay refund rate** (median refund delay 114.5h), `3.32%` NetCVR; 29/10 grouped split with `1.055%` held-out NetCVR (`scripts/run_v1_cascade_netcvr_benchmark.py`). The numeric feature is a slot-hash proxy and only 10 groups are held out — exploratory.

| Model (scored on true NetCVR) | Net Log Loss ↓ | Net ECE ↓ | Mean Pred (true 1.055%) |
| :--- | :---: | :---: | :---: |
| *Reference: gross-target CatBoost + Platt (target mismatch)* | *0.094252* | *0.053093* | *6.364% (~6× high)* |
| **Net-target historical mean (fair baseline)** | **0.059613** | 0.005507 | 1.606% |
| Net-target Logistic + OOF Platt (single tower) | 0.059379 | 0.004347 | 1.490% |
| Net-target CatBoost + OOF Platt (single tower) | 0.059419 | 0.005096 | 1.565% |
| Net-target `PairwiseDeltaGLM` + OOF Platt | 0.059528 | 0.005487 | 1.604% |
| Two-tower `CascadedNetCVRModel` + OOF Platt | 0.059642 | 0.004303 | 1.485% |

**Paired campaign bootstrap (95%)**: two-tower + Platt vs single-tower Logistic Log Loss gain `-0.000263 [-0.000958, +0.000107]`; vs historical mean `-0.000029 [-0.001119, +0.000747]` — both cross zero. Only single-tower CatBoost shows a tiny non-zero gain over the historical mean (`+0.000194`).

**Conclusion**: what holds is the **target-definition** finding — scoring NetCVR with a gross-CVR model overestimates it ~6× in high-refund streams, so the training target must be net conversion. **The two-tower architecture shows no gain on this data.** The v0.6.0 claim attributing "-37% Net Log Loss" to the two-tower design is withdrawn.

### Highlight 3: Upworthy Decision-Validity Retest (Part C + Part A — v0.6.1)

> **Part C** re-analyzes 2,634 existing `qwen3.8-27b` calls across 439 `exploratory.csv` holdout pairs by effect-size $z$ stratum & EB-deconvolved noise ceilings; **Part A** freezes 100 strictly disjoint `confirmatory.csv` pairs (`35/35/15/15` from a 4,073-pair pool; 40 batches / 400 zero-tool blind agent judgments) comparing `Monadic 1–5`, `Monadic 0–100`, `Dual Counterbalanced Pairwise`, and Confirmatory TF-IDF (full report in [`reports/v061-upworthy-decision-validity-retest.md`](reports/v061-upworthy-decision-validity-retest.md)).

| Arm (Part A Confirmatory Blind Retest) | Significant $z \ge 1.96$ (70) | 95% CI | Macro Regret (pp) | Tie Rate | Pop-Reweighted (4,073) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **EB Oracle Ceiling** | **98.94%** | — | **0.0073** | — | **81.75%** |
| Confirmatory TF-IDF + Logistic | 62.86% | `[51.4%, 74.3%]` | **0.2811** | 0% | **52.46%** |
| Monadic 1–5 Discrete | 57.86% (fails >50% gate) | `[48.6%, 67.1%]` | 0.3546 | **35.7%** | 47.80% |
| Monadic 0–100 Fine Scale | 62.86% | `[50.7%, 73.6%]` | 0.3128 | 2.9% | 46.45% |
| **Dual Counterbalanced Pairwise (`neither`)** | **68.57%** (passes gate) | **`[58.6%, 77.9%]`** | 0.2907 | 8.6% | 48.67% |
| **Dual Counterbalanced + Score Tiebreak** | **67.86%** | `[57.1%, 77.9%]` | 0.2961 | 7.1% | **50.75%** |

- **Protocol & Position-Bias Audit**: on $z \ge 1.96$, dual counterbalanced pairwise reaches `68.57%`, significantly beating 1–5 Monadic by **`+10.71 pp`** (`[+0.71, +20.71]`, non-zero); Part C `qwen3.8-27b` reaches `68.09%` (`76.36%` at $z \ge 3.0$) on significant pairs while exposing heavy first-position bias (`43.13%` A-share, $p=6.8\times 10^{-7}$), whereas Part A counterbalanced judging achieves `49.46%` (`50.00%` forced, $p \ge 0.94$).
- **Honest Boundaries**: does not significantly beat local TF-IDF (`[-8.57, +20.02]` crosses zero); drops to `48.7%–50.7%` when population-reweighted across all 4,073 pairs (69.9% are low-effect $z < 1.96$); Grouped OOF AI-feature increment crosses zero on `PairwiseDeltaGLM` (`[-0.000048, +0.000308]`). Position TrueIntent for **pre-launch screening, compliance/perception audit, and barrier diagnosis**, not replacing live A/B tests.

### Full 12-Benchmark Summary

| Evaluation Axis | Public Dataset / Task | Key Empirical Results | Scientific Conclusion & Boundary | Report |
| :--- | :--- | :--- | :--- | :--- |
| **v0.6.1 Decision-Validity Retest** | **Upworthy Part C + Part A** (439-pair stratification + 100 disjoint confirmatory pairs) | $z \ge 1.96$ counterbalanced pairwise **`68.57%`** (`qwen27b` `68.09%`), **`+10.71 pp`** over 1–5 Monadic, near-zero position bias (`49.46%`); vs. TF-IDF crosses zero; reweighted `48.7%–50.7%` | Supports pre-launch screening & `counterbalanced_pairwise` / `0–100` over 1–5 discrete monadic; does not beat TF-IDF or replace A/B; CTR proxy | [Report (zh)](reports/v061-upworthy-decision-validity-retest.md) |
| **v0.6 Small-Sample OOF Coverage** | **Upworthy Confirmatory** (200-exp holdout, 1.44M impressions, 12 draws at $G=20/30/40$) | 90% width restored from degenerate `1.0000` to `0.0265–0.0365` (coverage `91.8%–96.5%`); point prediction ties or trails the pooled-mean baseline | Engineering correctness only; near-zero-signal features, no AI features, CTR target | [Report (zh)](reports/v1-public-empirical-benchmarks.md) |
| **v0.6 High-Refund NetCVR Target** | **Alibaba CASCADE** (WWW 2026; 64,536 clicks, 51.10% post-pay refund rate) | Gross-as-net overestimates ~6×; net-target models are near-indistinguishable from the historical mean; two-tower shows no gain over single tower | Supports "train on net conversion"; does not support "two-tower is better"; observational, not copy A/B | [Report (zh)](reports/v1-public-empirical-benchmarks.md) |
| **A/B Business Modeling + AI Ablations** | **Upworthy Research Archive** (120 A/B tests, 937K impressions + 60-exp replay) | `catboost_plus_ssr_platt` Log Loss **0.063455** / ECE **0.00102** (**32×** better); 60-exp replay point estimates improved, 95% CIs cross zero | Probability calibration drives largest gain; SSR delta is exploratory on clicks | [Ablation](reports/开源案例-Upworthy真实AB文案AI特征消融.md) / [Replay](reports/release-041-validation.md) |
| **Human 5-Point Intent & 40-Product Pricing** | **Twin-2K-500** (4,410 five-point labels + 40 priced products, N=2,058/item) | 5-point: `BGE-M3 SSR` KS **0.8378** / Wasserstein **0.3647**; 40-product zero-shot: **`ρ ≈ -0.10`** (human test-retest `+0.735`) | Confirms SSR's distributional fidelity while proving **uncalibrated zero-shot simulation cannot replace real conversion data** | [Report (zh)](reports/开源案例-Twin2K500真人五级意向分布复现.md) |
| **Chinese SSR Root-Cause & Embeddings** | 4 control logs (180 vectors) + 60-item Chinese appliance stress set | `nomic-embed-text-v1.5` collapses (`cos=0.9468`); **`bge-m3`** restores `cos=0.5758`, 0 flags, 5/5 groups; Direct sharper on polite refusal (`ρ=0.940 vs. 0.808`) | Directly motivated `v0.6.0`'s `hybrid_gated` gating & polarity diagnostics | [Audit](reports/SSR-中文测量失真根因诊断.md) / [Benchmark](reports/中文向量模型-SSR压测横评.md) |
| **Price Control & 24-Persona A/A** | `qwen3.8-27b` + `bge-m3` (`zh-v0.2`) | Price drop (2999→2399) positive **3/3 runs** (`+0.321`, budget-sensitive `+0.862`); 24-persona A/A `|B-A|` drops `0.186 → 0.0122` (87.5% agreement) | All engineering controls pass; 4-persona subgroups remain noisy—always report ESS | [Report (zh)](reports/BGE-M3中文控制与大面板实测报告.md) |
| **Electronics Events & Unseen SKUs** | **REES46 Electronics** (676K views, 262K temporal holdout) | Logistic Log Loss `0.16619 → 0.16003`; 7,180 unseen SKUs improved by `0.00228` | Validates structured baselines & unseen-SKU diagnostics; no ad copy or settlements | [Report (zh)](reports/REES46-电子家电事件转化基线.md) |
| **Randomized Causal Uplift (RCT)** | **Hillstrom Email RCT** (64,000 randomized users, 3 arms) | Men's/Women's email conversion `+0.681pp / +0.311pp`, spend `+$0.77 / +$0.42`; binary IPW verified | Validates causal uplift & IPW policy rescorer; lacks raw email copy and prices | [Report (zh)](reports/Hillstrom-首轮评测.md) |
| **Additional Session / Action / Retail** | **UCI** (12,330 sessions), **OPeRA** (5,856 actions), **84.51° completejourney** (1.47M txns) | Pinned with SHA-256 hashes, independent holdouts & reproducible artifacts | Covers session conversion, next-action prediction & observational coupon repeat | [Index](docs/experiment-results.md) |

---

## 1. Web Workbench Deployment & Walkthrough

### 1. Choosing a Scoring Mode

Works with any OpenAI-compatible `/v1/chat/completions` provider (local LM Studio, Ollama, llama.cpp, or cloud APIs like OpenAI, DeepSeek, SiliconFlow, OpenRouter; API keys remain strictly in memory and are never persisted):

| Scoring Mode | Embedding Requirement | Best For |
| :--- | :--- | :--- |
| **`hybrid_gated` (Recommended in v0.6.0)** | `text-embedding-bge-m3` or `Qwen3-Embedding` | Combines SSR distributional fidelity with explicit refusal gating (`lexical_positivity_trap` defense) and 3D appliance orthogonal projection |
| **`direct_likert` (Zero-Embedding Quickstart)** | **None (leave embedding blank)** | Fastest setup with zero local embedding server; structured 1–5 + **0–100 fine scoring (`intent_score_0_100`)** tie-breaker, pairwise judging, ESS, and What-if follow-ups |
| **`ssr` (Pure Semantic Similarity)** | `text-embedding-bge-m3` (avoid `nomic-embed-text-v1.5`) | Strict comparability with classic SSR papers & legacy benchmarks |

### 2. Deployment Options

**Option A: One-Command Docker Deployment (Recommended)**

```bash
git clone https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
docker compose up --build
```

Open `http://127.0.0.1:8000` (Docker maps `host.docker.internal` automatically so host-local LM Studio/Ollama is reachable via `http://host.docker.internal:1234/v1`; state persists under `./data`).

**Option B: Local Source Deployment (Python >= 3.11, Node.js >= 20)**

```bash
# macOS / Linux
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install && npm run build)
PYTHONPATH=backend uvicorn trueintent.api:app --host 127.0.0.1 --port 8000
```

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend; npm install; npm run build; cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-trueintent.ps1
```

### 3. Five-Minute Walkthrough (`v0.6.0`)

Select **打开示例 (Open example)** on launch to inspect a saved appliance comparison with no API key required.

1. **Connect Model**: Click **Model Settings → Auto-Detect Local** (probes `1234 / 1235 / 11434 / 8080`) or enter a cloud OpenAI-compatible URL. Leave embedding blank for `direct_likert`, or select `bge-m3` + `hybrid_gated`.
2. **Build & Audit Panel**: Click **Generate Industry Personas** + **Persona Logic Validation**, or invert grounded personas from clickstream clusters & 90-day Q&A pain points via `/api/personas/ground` (or MCP).
3. **Run Isolated Counterbalanced Comparison & What-if**: Web UI defaults 2-variant comparisons to **`counterbalanced_pairwise`** (`2–8` variants support Monadic with `0–100` fine scoring). Optionally attach posters for VLM vision, enable **ground-truth isolation** and **early stopping**, inspect ESS, `position_bias_audit`, and 3D appliance friction dimensions, then run **Follow-up Hesitant Personas**.
4. **Calibrate Business Conversion & NetCVR**: Download the bundled synthetic demo ([training](examples/open-source-synthetic-business-demo.csv) / [forecast inputs](examples/synthetic-business-demo-prediction.csv) / [outcomes](examples/synthetic-business-demo-outcomes.csv)), train with **`oof_adaptive`** (or **`net_paid_rate`** when refund columns are present) grouped by `experiment`, freeze a SHA-256 forecast, and reconcile outcomes to inspect ITT 3-layer Gross/NetCVR & profit regret.

---

## 2. AI Agent Skill & 16-Tool MCP Plugin

TrueIntent includes a **zero-extra-dependency** JSON-RPC 2.0 MCP stdio server ([`backend/trueintent/mcp_server.py`](backend/trueintent/mcp_server.py)) bundled with **16 tools + 7 scientific honesty guardrails + 6-step SOP + parameter recipes**. Only backend Python dependencies are needed—**no frontend build and no port-8000 server required**.

### 1. Integration Methods

- **Method A: Official Plugin Bundle (Antigravity / Claude Code auto-discovered)**
  - Path: [`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json) containing `plugin.json` (`v0.6.0`), `mcp_config.json`, 7 guardrails ([`rules/AGENTS.md`](.agents/plugins/trueintent/rules/AGENTS.md)), 6-step workflow ([`skills/trueintent/SKILL.md`](.agents/plugins/trueintent/skills/trueintent/SKILL.md)), and the 16-tool reference ([`references/tools-v0.6.md`](.agents/plugins/trueintent/skills/trueintent/references/tools-v0.6.md)).
- **Method B: Standalone Agent Skill**
  - Copy [`.agents/skills/trueintent/`](.agents/skills/trueintent/SKILL.md) (including `SKILL.md` and `references/tools-v0.6.md`) into your project `.agents/skills/trueintent/` or global skills folder.
- **Method C: Generic MCP Client Configuration (Cursor / Claude Desktop / Windsurf / Cherry Studio)**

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
> On Windows, point `command` to `C:\path\to\TrueIntent\.venv\Scripts\python.exe`.

### 2. All 16 Exposed MCP Tools (`v0.6.0`)

| Category | Tool Name | Purpose |
| :--- | :--- | :--- |
| **Scenarios & Personas (4)** | `trueintent_list_anchor_packs` | List all 8 Chinese SSR anchor packs (including `appliance_3d_zh_v1` 3D orthogonal pack) |
| | `trueintent_generate_personas` | Generate stratified, audited industry personas (instant offline template or LLM) |
| | `trueintent_validate_personas` | Audit panels for budget contradictions, duplicates, diversity & weight concentration |
| | `trueintent_ground_personas_from_logs` | **v0.6.0**: Invert grounded 5D personas from clickstream funnel clusters + 90-day Q&A/review pain points |
| **Audits & Simulation (7)** | `trueintent_audit_stimulus_comprehension` | **v0.6.0**: Physically isolated stimulus-vs-truth audit (`price_unknown_rate`, `price_optimism_bias`, `condition_miss_rate`, refund alert) |
| | `trueintent_evaluate_pdp_sequence` | **v0.6.0**: 2–10 slot progressive PDP bounce gate + adjacent visual cosine redundancy (`> 0.88`) & proof-slot check |
| | `trueintent_compare_offers` | Multi-variant simulation with truth isolation, `counterbalanced_pairwise`, early stopping, `hybrid_gated`, 3D appliance, VLM, caching, committee & ESS |
| | `trueintent_followup_hesitant` | 1-round What-if probe on the 3–5 lowest-scoring/hesitant personas of a saved run |
| | `trueintent_cache_status` | Inspect or clear the SQLite content-hash LLM & embedding cache |
| | `trueintent_uncertainty_calibration` | Check ESS intra-model correlation $\rho$ calibration (conservative `0.25` vs. empirical) |
| | `trueintent_optimize_ssr_temperature` | Grid-search optimal SSR temperature against held-out human distributions or scalar scores |
| **Business & NetCVR (5)** | `trueintent_import_business_data` | Validate & ingest CSV/XLSX/JSON/Parquet conversion datasets (incl. refund/NetCVR/cost columns) with SHA-256 fingerprint |
| | `trueintent_list_business_imports` | List imported business dataset batches |
| | `trueintent_train_business_model` | Leak-free grouped holdout training (Grouped OOF + Cross-Conformal + `PairwiseDeltaGLM` + Two-Tower `CascadedNetCVRModel` + AI ablations) |
| | `trueintent_freeze_business_forecast` | Score pre-launch candidates and freeze an immutable SHA-256 forecast package |
| | `trueintent_reconcile_business_forecast` | Independently rescore frozen forecasts against actual outcomes (Log Loss, ECE, ITT 3-layer Gross/NetCVR & profit regret, verdict) |

### 3. Example Prompts

> *"Run a TrueIntent stimulus-vs-ground-truth comprehension audit on this ¥2,999 AC offer, then compare Variants A and B with `counterbalanced_pairwise` + `hybrid_gated` + `appliance_3d_zh_v1`, and probe the 5 most hesitant personas with a 6-year free compressor warranty."*
>
> *"Import our historical conversion + refund CSV into TrueIntent, train a Two-Tower Cascaded NetCVR model (`strategy=oof_adaptive`, `target=net_paid_rate`) grouped by `experiment`, freeze a forecast, and summarize held-out Net Log Loss and ECE."*

---

## 3. Chrome / Edge Visual Side Panel Extension

Test live JD, Tmall, Amazon product pages, social drafts, or job listings directly inside your browser without copy-pasting:

1. Start the TrueIntent backend (`http://127.0.0.1:8000`).
2. Open `chrome://extensions` (or `edge://extensions`) and enable **Developer mode**.
3. Click **Load unpacked** and select [`extensions/chrome-sidebar`](extensions/chrome-sidebar).
4. Open the sidebar $\rightarrow$ **Auto-Detect Local Model** $\rightarrow$ **Grab Current Page** (automatically captures an above-the-fold viewport screenshot via `captureVisibleTab` and uploads it to `/api/materials/upload` for VLM vision, plus scrapes carousel slots & price/coupon overlays) $\rightarrow$ toggle ground-truth isolation or counterbalanced pairwise judging and run diagnosis + What-if probes.

See [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md) for details.

---

## REST API & CLI Quick Reference

### Key REST API Groups (FastAPI)

| Domain | Endpoints |
| :--- | :--- |
| **Perception / PDP / Personas** | `POST /api/comprehension/audit` · `POST /api/pdp-sequence/evaluate` · `POST /api/personas/ground` · `POST /api/personas/generate` · `POST /api/personas/validate` · `POST /api/materials/upload` |
| **Simulation / Probes / Replay** | `POST /api/experiments` · `POST /api/experiments/{id}/followup` · `POST /api/experiments/{id}/replay` · `POST /api/experiments/{id}/ssr-features` · `POST /api/experiments/{id}/comprehension-features` · `POST /api/experiments/{id}/lock` |
| **Business Modeling & NetCVR** | `POST /api/business-data/imports` · `POST /api/business-models/train` · `POST /api/business-forecasts` · `POST /api/business-forecasts/{id}/reconciliations` · `POST /api/business-reconciliations/{id}/assignment-audit` |
| **Benchmarks & Evaluators** | `GET /api/benchmarks` · `POST /api/evaluations/run` · `POST /api/evaluations/ranking/run` · `POST /api/evaluations/intent/run` · `POST /api/evaluations/uplift/run` |

### Common CLI Commands

Activate your virtual environment with `PYTHONPATH=backend`:

```bash
# 1. Download & SHA-256-verify public datasets (stored locally in git-ignored data/)
python -m trueintent.download upworthy
python -m trueintent.download twin-persona
python -m trueintent.download hillstrom
python -m trueintent.download rees46-electronics

# 2. Reproduce headline benchmarks (including v0.6.1 Upworthy Part C/A validity retest, OOF & CASCADE NetCVR)
python scripts/analyze_upworthy_part_c_strata.py
python scripts/prepare_upworthy_v061_retest.py
python scripts/evaluate_upworthy_v061_retest.py
python scripts/run_v1_upworthy_fixed_holdout_variance.py
python scripts/run_v1_cascade_netcvr_benchmark.py
python scripts/evaluate_upworthy_business_ablation.py
python scripts/evaluate_twin_intent_distribution.py

# 3. Chinese SSR embedding polarity audit & stress benchmark
python -m trueintent.ssr_diagnostics audit-controls --output reports/ssr-root-cause-audit.json
python -m trueintent.ssr_diagnostics benchmark-embedding --base-url http://127.0.0.1:1235/v1 --embedding-model text-embedding-bge-m3 --anchor-version zh-v0.2 --output reports/my-embed.json

# 4. Independent evaluators & preregistration freeze
python -m trueintent.evaluation predictions.csv labels.csv --output eval.json
python -m trueintent.preregistration freeze examples/preregistration-example.json

# 5. Launch 16-tool zero-dependency MCP stdio server
python -m trueintent.mcp_server
```

---

## Testing, Repository Structure & Roadmap

```bash
# Fast regression suite (206 passed: isolation, pairwise, 3D appliance, PDP sequence, OOF & NetCVR)
PYTHONPATH=backend python -m pytest backend/tests -m "not slow" -q

# Type-check & build frontend
(cd frontend && npm run build)
```

```text
TrueIntent/
├── backend/trueintent/
│   ├── comprehension_audit.py   # Physical stimulus/ground-truth isolation & price perception audit
│   ├── pdp_sequence.py          # Two-stage progressive PDP bounce gate & visual cosine redundancy
│   ├── persona_grounding.py     # Clickstream funnel + 90-day Q&A/review persona inversion
│   ├── runner.py / ssr.py       # Counterbalanced pairwise, Hybrid Gated, 3D appliance SSR & early stop
│   ├── business_training.py     # Grouped holdouts, Grouped K-Fold OOF & Cross-Conformal intervals
│   ├── business_estimators.py   # PairwiseDeltaGLM & Two-Tower CascadedNetCVRModel
│   ├── business_reconcile.py    # SHA-256 frozen reconciliation & ITT 3-layer NetCVR/profit regret
│   ├── netcvr_benchmark.py      # Alibaba CASCADE & preregistered paired bootstrap evaluators
│   ├── mcp_server.py            # 16-tool zero-dependency JSON-RPC 2.0 MCP stdio server
│   └── api.py / storage.py      # FastAPI backend & backward-compatible SQLite persistence
├── frontend/src/                # React 19 + TypeScript 4-workspace frontend
├── .agents/
│   ├── plugins/trueintent/      # Official v0.6.1 plugin bundle (7 rules + 16-tool reference)
│   └── skills/trueintent/       # Standalone Agent Skill + references/tools-v0.6.md
├── extensions/chrome-sidebar/   # Manifest V3 viewport screenshot + carousel/coupon capture sidebar
├── scripts/                     # Public benchmark reproduction & Windows quick-start scripts
├── examples/                    # 60-item Chinese stress set, synthetic business demos & templates
└── docs/ & reports/             # Engineering logs, benchmark index & reproducible reports
```

### Roadmap (`v0.6.1 → v1.0.0`)

- **`v0.6.1` (Current, honesty patch)**: naive baselines added and the two public benchmark claims corrected (two-tower shows no gain; with near-zero-signal features no model beats the pooled mean); early stopping now batches personas in seeded segment-stratified order; truth isolation is now auto (on whenever a VisibleStimulus or GroundTruthLedger is supplied, otherwise every run is flagged `ground_truth_exposed_legacy`); `206/206` fast regression pass.
- **`v0.6.0`**: Full architectural upgrade, 16-tool MCP/Skill plugin, Chrome visual capture extension, and 11 reproducible public/controlled benchmarks.
- **Formal `v1.0.0` Gate**: Requires **15–25 SHA-256 pre-launch frozen prospective enterprise A/B tests** passing real business reconciliation on NetCVR and ITT net contribution profit regret (`prospectively_validated`).

---

## License & Commercial Authorization

- Source code is licensed under the [**PolyForm Noncommercial License 1.0.0**](LICENSE) (Source-Available, Noncommercial; see [`NOTICE`](NOTICE)):
  - ✅ **Permitted for free**: personal study, academic research, educational institutions, charitable/noncommercial organizations, and community contributions;
  - ❌ **Commercial use prohibited without authorization**: any commercial use—including internal enterprise production use, commercial SaaS/API hosting, paid extensions, or client consulting delivery—requires a separate written commercial license from the author.
- **Commercial Licensing Contact**: `suncityldp@icloud.com`
- `data/` is excluded via `.gitignore`: **no restricted third-party raw datasets are redistributed** in this repository.
- When deploying with commercial authorization on proprietary business data, run locally in an isolated environment and follow the data privacy and anti-leakage guidelines in [`CONTRIBUTING.md`](CONTRIBUTING.md).

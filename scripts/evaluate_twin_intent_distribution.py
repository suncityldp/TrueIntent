"""Public open-source benchmark on Twin-2K-500:
Part A: 40 real consumer products at exact prices (N=2,058 real human purchase rates)
        comparing BGE-M3 SSR vs Direct 1-5 Likert vs Human Wave1-3->Wave4 retest ceiling.
Part B: 6 real 5-point Likert survey items evaluated through trueintent.intent_evaluation
        (macro Wasserstein 1-5 & macro KS similarity) vs Uniform & Human retest ceiling.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from scipy.stats import pearsonr, spearmanr

from trueintent.intent_evaluation import evaluate as evaluate_five_level_intent
from trueintent.models import Provider
from trueintent.provider import ModelClient
from trueintent.ssr import diagnose_ssr_run, score


ROOT = Path(__file__).resolve().parents[1]
TWIN_DIR = ROOT / "data" / "twin"

# Official-style English 5-point anchors for purchase intent & agreement
EN_PURCHASE_ANCHOR_SETS = [
    [
        "It's very unlikely that I would buy this product at this price.",
        "It's somewhat unlikely that I would buy this product.",
        "I am neutral and undecided about buying this product.",
        "I am somewhat likely to buy this product.",
        "It's very likely that I would definitely buy this product.",
    ],
    [
        "No, I would definitely not purchase this item.",
        "I probably would not purchase this item.",
        "I might or might not purchase this item.",
        "I would probably purchase this item.",
        "Yes, I would definitely purchase this item.",
    ],
]

EN_AGREEMENT_ANCHOR_SETS = [
    [
        "I strongly disagree with this statement.",
        "I somewhat disagree with this statement.",
        "I neither agree nor disagree with this statement.",
        "I somewhat agree with this statement.",
        "I strongly agree with this statement.",
    ],
    [
        "Disagree strongly; I completely reject this view.",
        "Disagree a little; I lean against this view.",
        "Neutral; I am completely undecided on this.",
        "Agree a little; I lean toward accepting this view.",
        "Agree strongly; I completely support this view.",
    ],
]

US_PANEL_3 = [
    {"id": "us1", "profile": "Budget-conscious single-income household ($40k/yr), shops store brands and closely compares grocery unit prices before buying."},
    {"id": "us2", "profile": "Middle-income suburban family ($85k/yr), balances trusted national brands with reasonable everyday value."},
    {"id": "us3", "profile": "Higher-income urban professional ($150k/yr), prioritizes convenience and brand familiarity over small price differences."},
]

US_PANEL_6 = [
    {"id": "lik1", "profile": "Cautious 58-year-old retired accountant who dislikes risk and evaluates numbers carefully."},
    {"id": "lik2", "profile": "Practical 36-year-old parent of two focused on everyday household safety and clear trade-offs."},
    {"id": "lik3", "profile": "Analytical 28-year-old engineer who thinks in probabilities and expected value."},
    {"id": "lik4", "profile": "Optimistic 24-year-old graduate student open to moderate chances and new policies."},
    {"id": "lik5", "profile": "Skeptical 47-year-old small business owner wary of mandatory costs and hidden downsides."},
    {"id": "lik6", "profile": "Empathetic 63-year-old nurse who prioritizes preventing harm even when costs are noticeable."},
]

PRODUCT_SYSTEM = (
    "You are an independent U.S. grocery shopper matching the given household profile. "
    "Read the product and exact price carefully. Return ONLY a JSON object with two keys: "
    '"natural_response" (1-2 sentences in first person stating whether you would buy it at this price and why, without mentioning numbers 1-5) '
    'and "direct_level" (integer 1 to 5 where 1=definitely would not buy, 3=unsure, 5=definitely would buy).'
)

LIKERT_SYSTEM = (
    "You are an independent U.S. survey respondent matching the given profile. "
    "Read the scenario and statement carefully. Return ONLY a JSON object with two keys: "
    '"natural_response" (1-2 sentences in first person expressing how strongly you disagree or agree and why, without mentioning numbers 1-5) '
    'and "direct_level" (integer 1 to 5 where 1=Disagree strongly, 2=Disagree a little, 3=Neither agree nor disagree, 4=Agree a little, 5=Agree strongly).'
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def parse_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    if "</think>" in text:
        text = text.split("</think>")[-1].strip()
    if text.startswith("```json"):
        text = text[7:].removesuffix("```").strip()
    elif text.startswith("```"):
        text = text[3:].removesuffix("```").strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start:end + 1]
    return json.loads(text)


def pairwise_ranking_accuracy(truth: list[float], pred: list[float]) -> float:
    wins = 0
    total = 0
    for i in range(len(truth)):
        for j in range(i + 1, len(truth)):
            if abs(truth[i] - truth[j]) < 1e-9:
                continue
            total += 1
            if (truth[i] - truth[j]) * (pred[i] - pred[j]) > 0:
                wins += 1
            elif pred[i] == pred[j]:
                wins += 0.5
    return wins / total if total else 0.0


async def call_chat_batch(
    base_url: str,
    chat_model: str,
    system_prompt: str,
    jobs: list[tuple[str, str, str]],
    concurrency: int = 4,
    temperature: float = 0.2,
) -> list[dict[str, Any]]:
    sem = asyncio.Semaphore(concurrency)
    url = base_url.rstrip("/") + "/chat/completions"

    async def run_one(client: httpx.AsyncClient, qid: str, pid: str, user_prompt: str) -> dict[str, Any]:
        payload = {
            "model": chat_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with sem:
            for attempt in range(2):
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                raw = resp.json()
                try:
                    parsed = parse_json_object(raw["choices"][0]["message"]["content"])
                    level = int(parsed["direct_level"])
                    text = str(parsed["natural_response"]).strip()
                    if level not in (1, 2, 3, 4, 5) or not text:
                        raise ValueError("invalid parsed fields")
                    return {
                        "qid": qid,
                        "pid": pid,
                        "natural_response": text,
                        "direct_level": level,
                        "usage": raw.get("usage") or {},
                    }
                except Exception:
                    if attempt == 1:
                        raise

    async with httpx.AsyncClient(timeout=120.0) as client:
        return await asyncio.gather(*(run_one(client, qid, pid, prompt) for qid, pid, prompt in jobs))


def to_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


async def run_benchmark(base_url: str, chat_model: str, embedding_model: str, concurrency: int) -> dict[str, Any]:
    cat_path = TWIN_DIR / "question_catalog.json"
    w13_path = TWIN_DIR / "wave1_3_response.csv"
    w4_path = TWIN_DIR / "wave4_response.csv"
    catalog = {q["QuestionID"]: q for q in json.loads(cat_path.read_text(encoding="utf-8"))}
    w13_rows = load_csv_rows(w13_path)
    w4_rows = load_csv_rows(w4_path)

    # ---------------- PART A: 40 Consumer Products at Exact Prices ----------------
    product_qids = [f"QID9_{i}" for i in range(1, 41)]
    human_w4_rate: dict[str, float] = {}
    human_w13_rate: dict[str, float] = {}
    human_w4_n: dict[str, int] = {}
    for qid in product_qids:
        w4_vals = [r[qid].strip() for r in w4_rows if r.get(qid, "").strip() in ("1", "2", "1.0", "2.0")]
        w13_vals = [r[qid].strip() for r in w13_rows if r.get(qid, "").strip() in ("1", "2", "1.0", "2.0")]
        human_w4_n[qid] = len(w4_vals)
        human_w4_rate[qid] = sum(v in ("1", "1.0") for v in w4_vals) / len(w4_vals)
        human_w13_rate[qid] = sum(v in ("1", "1.0") for v in w13_vals) / len(w13_vals)

    prod_jobs = []
    for qid in product_qids:
        qtext = catalog[qid]["QuestionText"].strip()
        for persona in US_PANEL_3:
            user_prompt = f"Household profile: {persona['profile']}\n\nShopping scenario:\n{qtext}"
            prod_jobs.append((qid, persona["id"], user_prompt))

    t0 = time.perf_counter()
    prod_results = await call_chat_batch(base_url, chat_model, PRODUCT_SYSTEM, prod_jobs, concurrency=concurrency)
    prod_chat_sec = round(time.perf_counter() - t0, 2)

    provider = Provider(base_url=base_url, chat_model=chat_model, embedding_model=embedding_model, embedding_prefix="")
    embed_client = ModelClient(provider)
    try:
        prod_texts = [r["natural_response"] for r in prod_results]
        prod_anchor_flat = [a for g in EN_PURCHASE_ANCHOR_SETS for a in g]
        prod_vecs = await embed_client.embed(prod_texts + prod_anchor_flat)
        prod_resp_vecs = prod_vecs[:len(prod_texts)]
        prod_anc_vecs = [prod_vecs[len(prod_texts) + i * 5: len(prod_texts) + (i + 1) * 5] for i in range(len(EN_PURCHASE_ANCHOR_SETS))]
        prod_ssr_diag = diagnose_ssr_run(prod_resp_vecs, prod_anc_vecs)

        ssr_by_q: dict[str, list[float]] = {qid: [] for qid in product_qids}
        top2_by_q: dict[str, list[float]] = {qid: [] for qid in product_qids}
        dir_by_q: dict[str, list[float]] = {qid: [] for qid in product_qids}
        for rec, vec in zip(prod_results, prod_resp_vecs, strict=True):
            sc = score(vec, prod_anc_vecs, anchor_set_version="en-purchase-v1")
            ssr_by_q[rec["qid"]].append(sc["expected_intent_score"])
            top2_by_q[rec["qid"]].append(sc["intent_distribution"][3] + sc["intent_distribution"][4])
            dir_by_q[rec["qid"]].append(float(rec["direct_level"]))

        truth_list = [human_w4_rate[q] for q in product_qids]
        retest_list = [human_w13_rate[q] for q in product_qids]
        ssr_list = [float(np.mean(ssr_by_q[q])) for q in product_qids]
        top2_list = [float(np.mean(top2_by_q[q])) for q in product_qids]
        dir_list = [float(np.mean(dir_by_q[q])) for q in product_qids]

        part_a = {
            "products_count": len(product_qids),
            "human_respondents_per_product": min(human_w4_n.values()),
            "total_human_wave4_ratings": sum(human_w4_n.values()),
            "personas_per_product": len(US_PANEL_3),
            "chat_calls": len(prod_results),
            "chat_elapsed_seconds": prod_chat_sec,
            "ssr_diagnostics": prod_ssr_diag,
            "metrics": {
                "human_wave1_3_retest_ceiling": {
                    "spearman_rho": float(spearmanr(truth_list, retest_list).statistic),
                    "pearson_r": float(pearsonr(truth_list, retest_list).statistic),
                    "pairwise_ranking_accuracy": pairwise_ranking_accuracy(truth_list, retest_list),
                },
                "bge_m3_ssr_expected_intent": {
                    "spearman_rho": float(spearmanr(truth_list, ssr_list).statistic),
                    "pearson_r": float(pearsonr(truth_list, ssr_list).statistic),
                    "pairwise_ranking_accuracy": pairwise_ranking_accuracy(truth_list, ssr_list),
                },
                "bge_m3_ssr_top2_probability": {
                    "spearman_rho": float(spearmanr(truth_list, top2_list).statistic),
                    "pearson_r": float(pearsonr(truth_list, top2_list).statistic),
                    "pairwise_ranking_accuracy": pairwise_ranking_accuracy(truth_list, top2_list),
                },
                "direct_likert_mean": {
                    "spearman_rho": float(spearmanr(truth_list, dir_list).statistic),
                    "pearson_r": float(pearsonr(truth_list, dir_list).statistic),
                    "pairwise_ranking_accuracy": pairwise_ranking_accuracy(truth_list, dir_list),
                },
            },
            "items": [
                {
                    "qid": q,
                    "human_wave4_purchase_rate": human_w4_rate[q],
                    "human_wave1_3_purchase_rate": human_w13_rate[q],
                    "bge_m3_ssr_score": float(np.mean(ssr_by_q[q])),
                    "direct_likert_mean": float(np.mean(dir_by_q[q])),
                    "snippet": catalog[q]["QuestionText"].replace("\n", " ")[:120],
                }
                for q in product_qids
            ],
        }

        # ---------------- PART B: 6 Real 5-Point Likert Distributions ----------------
        likert_qids = ["QID171", "QID172", "QID173", "QID174", "QID175", "QID176"]
        w4_counts: dict[str, list[int]] = {}
        w13_probs: dict[str, list[float]] = {}
        for qid in likert_qids:
            c4 = Counter(int(float(r[qid])) for r in w4_rows if r.get(qid, "").strip())
            c13 = Counter(int(float(r[qid])) for r in w13_rows if r.get(qid, "").strip())
            w4_counts[qid] = [c4.get(lv, 0) for lv in range(1, 6)]
            tot13 = sum(c13.get(lv, 0) for lv in range(1, 6))
            w13_probs[qid] = [c13.get(lv, 0) / tot13 for lv in range(1, 6)]

        lik_jobs = []
        for qid in likert_qids:
            qtext = catalog[qid]["QuestionText"].strip()
            for persona in US_PANEL_6:
                lik_jobs.append((qid, persona["id"], f"Respondent profile: {persona['profile']}\n\nSurvey question:\n{qtext}"))

        t1 = time.perf_counter()
        lik_results = await call_chat_batch(base_url, chat_model, LIKERT_SYSTEM, lik_jobs, concurrency=concurrency)
        lik_chat_sec = round(time.perf_counter() - t1, 2)

        lik_texts = [r["natural_response"] for r in lik_results]
        lik_anchor_flat = [a for g in EN_AGREEMENT_ANCHOR_SETS for a in g]
        lik_vecs = await embed_client.embed(lik_texts + lik_anchor_flat)
        lik_resp_vecs = lik_vecs[:len(lik_texts)]
        lik_anc_vecs = [lik_vecs[len(lik_texts) + i * 5: len(lik_texts) + (i + 1) * 5] for i in range(len(EN_AGREEMENT_ANCHOR_SETS))]
        lik_ssr_diag = diagnose_ssr_run(lik_resp_vecs, lik_anc_vecs)

        ssr_pmf_by_q: dict[str, list[list[float]]] = {qid: [] for qid in likert_qids}
        dir_cnt_by_q: dict[str, Counter] = {qid: Counter() for qid in likert_qids}
        for rec, vec in zip(lik_results, lik_resp_vecs, strict=True):
            sc = score(vec, lik_anc_vecs, anchor_set_version="en-agreement-v1")
            ssr_pmf_by_q[rec["qid"]].append(sc["intent_distribution"])
            dir_cnt_by_q[rec["qid"]][rec["direct_level"]] += 1

        label_csv = to_csv_bytes(["id", "count_1", "count_2", "count_3", "count_4", "count_5"], [
            [qid, *w4_counts[qid]] for qid in likert_qids
        ])
        uniform_csv = to_csv_bytes(["id", "p1", "p2", "p3", "p4", "p5"], [
            [qid, 0.2, 0.2, 0.2, 0.2, 0.2] for qid in likert_qids
        ])
        retest_csv = to_csv_bytes(["id", "p1", "p2", "p3", "p4", "p5"], [
            [qid, *[f"{p:.8f}" for p in w13_probs[qid]]] for qid in likert_qids
        ])
        ssr_csv = to_csv_bytes(["id", "p1", "p2", "p3", "p4", "p5"], [
            [qid, *[f"{float(v):.8f}" for v in np.mean(ssr_pmf_by_q[qid], axis=0)]] for qid in likert_qids
        ])
        direct_csv = to_csv_bytes(["id", "p1", "p2", "p3", "p4", "p5"], [
            [qid, *[f"{dir_cnt_by_q[qid].get(lv, 0) / len(US_PANEL_6):.8f}" for lv in range(1, 6)]] for qid in likert_qids
        ])

        eval_retest = evaluate_five_level_intent(retest_csv, label_csv)
        eval_uniform = evaluate_five_level_intent(uniform_csv, label_csv)
        eval_ssr = evaluate_five_level_intent(ssr_csv, label_csv)
        eval_direct = evaluate_five_level_intent(direct_csv, label_csv)

        part_b = {
            "stimuli_count": len(likert_qids),
            "personas_per_stimulus": len(US_PANEL_6),
            "total_human_wave4_ratings": eval_ssr["human_ratings"],
            "chat_calls": len(lik_results),
            "chat_elapsed_seconds": lik_chat_sec,
            "ssr_diagnostics": lik_ssr_diag,
            "independent_intent_evaluator_results": {
                "human_wave1_3_retest_ceiling": {
                    "macro_wasserstein_1_to_5": eval_retest["macro_wasserstein_1_to_5"],
                    "macro_ks_similarity": eval_retest["macro_ks_similarity"],
                },
                "uniform_baseline": {
                    "macro_wasserstein_1_to_5": eval_uniform["macro_wasserstein_1_to_5"],
                    "macro_ks_similarity": eval_uniform["macro_ks_similarity"],
                },
                "bge_m3_ssr": {
                    "macro_wasserstein_1_to_5": eval_ssr["macro_wasserstein_1_to_5"],
                    "macro_ks_similarity": eval_ssr["macro_ks_similarity"],
                    "items": eval_ssr["items"],
                },
                "direct_likert": {
                    "macro_wasserstein_1_to_5": eval_direct["macro_wasserstein_1_to_5"],
                    "macro_ks_similarity": eval_direct["macro_ks_similarity"],
                    "items": eval_direct["items"],
                },
            },
        }
    finally:
        await embed_client.client.aclose()

    return {
        "task": "twin_2k_500_public_human_intent_benchmark",
        "evaluation_status": "public_human_survey_benchmark",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "LLM-Digital-Twin/Twin-2K-500 (Hugging Face Public)",
        "source_sha256": {
            "question_catalog.json": sha256_file(cat_path),
            "wave1_3_response.csv": sha256_file(w13_path),
            "wave4_response.csv": sha256_file(w4_path),
        },
        "chat_model": chat_model,
        "embedding_model": embedding_model,
        "part_a_40_products_purchase_rate": part_a,
        "part_b_6_likert_5level_distribution": part_b,
        "scope": "美国公开消费者问卷基准，验证群体购买率排序与五级分布还原能力；不能直接外推中国家电真实支付率。",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:1235/v1")
    parser.add_argument("--chat-model", default="qwen3.8-27b-gsq-rco")
    parser.add_argument("--embedding-model", default="text-embedding-bge-m3")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "twin-intent-distribution-benchmark.json")
    args = parser.parse_args()

    report = asyncio.run(run_benchmark(args.base_url, args.chat_model, args.embedding_model, args.concurrency))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    pa = report["part_a_40_products_purchase_rate"]
    pb = report["part_b_6_likert_5level_distribution"]
    print("=== TWIN-2K-500 PART A: 40 REAL PRODUCTS (N=2,058 HUMANS EACH) ===", flush=True)
    for name, m in pa["metrics"].items():
        print(f"  {name:32s} | rho={m['spearman_rho']:+.3f} | r={m['pearson_r']:+.3f} | pairwise={m['pairwise_ranking_accuracy']*100:5.1f}%", flush=True)
    print("  SSR health flags:", pa["ssr_diagnostics"]["health_flags"], flush=True)
    print("\n=== TWIN-2K-500 PART B: 6 REAL 5-POINT LIKERT ITEMS (trueintent.intent_evaluation) ===", flush=True)
    for name, m in pb["independent_intent_evaluator_results"].items():
        print(f"  {name:32s} | Wasserstein={m['macro_wasserstein_1_to_5']:.4f} | KS_sim={m['macro_ks_similarity']:.4f}", flush=True)
    print("Saved:", args.output, flush=True)


if __name__ == "__main__":
    main()

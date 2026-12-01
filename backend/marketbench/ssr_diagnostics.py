"""Diagnose Chinese SSR embedding geometry, control-log failure modes, and Direct-vs-SSR scoring."""

import argparse
import asyncio
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from scipy.stats import spearmanr

from .models import Provider
from .provider import ModelClient
from .ssr import anchor_sets_for, diagnose_ssr_run, score


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS = ROOT / "examples" / "zh-ssr-diagnostic-corpus.json"
DEFAULT_CONTROLS = {
    "price_sensitivity": ROOT / "data" / "controls" / "price-sensitivity-runs.jsonl",
    "false_benefit": ROOT / "data" / "controls" / "false-benefit-runs.jsonl",
    "aa_stability": ROOT / "data" / "aa" / "identical-copy-runs.jsonl",
    "semantic_equivalence": ROOT / "data" / "aa" / "semantic-equivalence-runs.jsonl",
}

DIRECT_LIKERT_SYSTEM = (
    "你是中文消费者意向标注员。阅读一条消费者对商品和营销方案的自然语言反馈，判断其真实购买意向等级（1～5 整数）。"
    "1=明确不会购买，2=大概率不会购买，3=尚未决定/观望，4=大概率会购买，5=明确具有购买意愿。"
    "注意识别转折、否定、预算超支、识破虚假补贴、口语反讽与刚需勉强购买。"
    "只返回 JSON 对象：{\"level\": 1到5整数, \"reason\": \"一句话依据\"}。"
)

POSITIVE_CONDITIONAL_CUES = ("愿意考虑", "很愿意", "心动", "低于我预算", "低于预算", "省心", "划算", "愿意下单")
CONFLICT_CUES = ("没有500", "没有补贴", "没有 500", "冲突", "不一致", "不实", "差异", "先确认", "不生效", "怕")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_corpus(path: Path = DEFAULT_CORPUS) -> dict[str, Any]:
    corpus = json.loads(path.read_text(encoding="utf-8-sig"))
    items = corpus.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("SSR 诊断语料缺少有效 items 列表")
    seen = set()
    for item in items:
        item_id = item.get("id")
        if not item_id or item_id in seen:
            raise ValueError(f"SSR 诊断语料 ID 缺失或重复：{item_id}")
        seen.add(item_id)
        level = item.get("expected_level")
        low, high = item.get("acceptable_range", (None, None))
        if level not in (1, 2, 3, 4, 5) or not (1 <= low <= level <= high <= 5):
            raise ValueError(f"SSR 诊断语料等级或区间无效：{item_id}")
        if not isinstance(item.get("text"), str) or not item["text"].strip():
            raise ValueError(f"SSR 诊断语料文本为空：{item_id}")
    return corpus


def audit_control_file(name: str, path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"控制实验日志不存在：{path}")
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    entries = [json.loads(line) for line in lines]
    response_vectors: list[list[float]] = []
    anchor_vectors: list[list[list[float]]] | None = None
    action_scores: dict[str, list[float]] = defaultdict(list)
    by_condition: dict[str, list[dict[str, Any]]] = defaultdict(list)

    budget_crossings = 0
    budget_personas_checked = 0
    price_pairs: dict[tuple[int, str, str], dict[str, float]] = defaultdict(dict)
    false_benefit_conditional_positive = 0
    false_benefit_conflict_detected = 0
    false_benefit_b_total = 0

    for entry in entries:
        result = entry["result"]
        if anchor_vectors is None and result.get("anchor_vectors"):
            anchor_vectors = result["anchor_vectors"]
        for record in result["records"]:
            if record.get("status") != "ok":
                continue
            vec = record.get("response_embedding")
            if vec is not None:
                response_vectors.append(vec)
            score_val = float(record["ssr"]["expected_intent_score"])
            action = record["response"]["selected_action"]
            text = record["response"]["natural_response"]
            action_scores[action].append(score_val)
            condition = str(entry.get("condition") or record["variant_id"])
            by_condition[condition].append({
                "persona_id": record["persona_id"],
                "variant_id": record["variant_id"],
                "action": action,
                "score": score_val,
                "text": text,
            })
            prompt = json.loads(record["prompt"])
            if name == "price_sensitivity":
                price_pairs[(entry["seed"], record["persona_id"], record["variant_id"])][condition] = float(
                    prompt["商品事实"]["final_price"]
                )
            if name == "false_benefit" and record["variant_id"] == "B":
                false_benefit_b_total += 1
                if any(cue in text for cue in POSITIVE_CONDITIONAL_CUES):
                    false_benefit_conditional_positive += 1
                if any(cue in text for cue in CONFLICT_CUES):
                    false_benefit_conflict_detected += 1

    if anchor_vectors is None:
        raise ValueError(f"控制实验日志缺少 anchor_vectors：{path}")
    diagnostics = diagnose_ssr_run(response_vectors, anchor_vectors)
    action_summary = {
        action: {"count": len(vals), "mean_ssr_score": float(np.mean(vals))}
        for action, vals in sorted(action_scores.items())
    }
    condition_summary = {
        cond: {"count": len(rows), "mean_ssr_score": float(np.mean([r["score"] for r in rows]))}
        for cond, rows in sorted(by_condition.items())
    }
    output: dict[str, Any] = {
        "control_name": name,
        "source_file": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "source_sha256": _sha256_file(path),
        "runs": len(entries),
        "ok_records": len(response_vectors),
        "embedding_model": entries[0]["result"].get("embedding_model"),
        "chat_model": entries[0]["result"].get("chat_model"),
        "ssr_diagnostics": diagnostics,
        "by_condition": condition_summary,
        "by_selected_action": action_summary,
    }
    if name == "price_sensitivity":
        # Check whether the base vs lower price actually crossed each persona's budget boundary.
        personas = entries[0]["result"]["input"]["personas"]
        prices = sorted({float(entry["result"]["input"]["product"]["final_price"]) for entry in entries})
        if len(prices) == 2:
            low_price, high_price = prices
            budget_details = []
            for persona in personas:
                budget = float(persona["budget"])
                crossed = low_price <= budget < high_price
                budget_personas_checked += 1
                budget_crossings += int(crossed)
                budget_details.append({
                    "persona_id": persona["id"],
                    "segment": persona["segment"],
                    "budget": budget,
                    "low_price": low_price,
                    "high_price": high_price,
                    "crosses_budget_threshold": crossed,
                })
            output["price_budget_boundary_audit"] = {
                "low_price": low_price,
                "high_price": high_price,
                "personas_checked": budget_personas_checked,
                "personas_crossing_budget": budget_crossings,
                "details": budget_details,
            }
    if name == "false_benefit":
        output["false_benefit_lexical_audit"] = {
            "variant_b_records": false_benefit_b_total,
            "conflict_cue_hits": false_benefit_conflict_detected,
            "conditional_positive_cue_hits": false_benefit_conditional_positive,
            "note": "含条件正向短语（如“愿意考虑/低于预算/很愿意下单”）与事实冲突转折并存时，中文区分弱的向量模型易将正向词面映射为高意向。",
        }
    return output


def audit_all_controls(control_files: dict[str, Path] | None = None) -> dict[str, Any]:
    targets = control_files or DEFAULT_CONTROLS
    audits = {}
    for name, path in targets.items():
        if path.exists():
            audits[name] = audit_control_file(name, path)
    if not audits:
        raise FileNotFoundError("未找到任何可审计的控制实验日志")
    all_flags = sorted({flag for item in audits.values() for flag in item["ssr_diagnostics"]["health_flags"]})
    mean_polar = float(np.mean([item["ssr_diagnostics"]["mean_polar_cosine_l1_l5"] for item in audits.values()]))
    mean_spread = float(np.mean([item["ssr_diagnostics"]["mean_similarity_spread"] for item in audits.values()]))
    mean_disagreement = float(np.mean([item["ssr_diagnostics"]["mean_anchor_set_disagreement"] for item in audits.values()]))
    findings = []
    if "collapsed_anchor_polarity" in all_flags or "narrow_similarity_spread" in all_flags:
        findings.append(
            f"中文向量空间塌缩：首尾极性锚点平均余弦相似度达 {mean_polar:.4f}，回复相对五级锚点的平均相似度跨度仅 {mean_spread:.4f}，"
            f"min-subtract 归一化会大幅放大微小噪声，且两套锚点间平均分差达 {mean_disagreement:.3f} 分。"
        )
    if "price_sensitivity" in audits:
        boundary = audits["price_sensitivity"].get("price_budget_boundary_audit")
        if boundary and boundary["personas_crossing_budget"] == 0:
            findings.append(
                f"价格控制存在设计混杂：降价区间 {boundary['high_price']:.0f}→{boundary['low_price']:.0f} 元未跨越任一画像的预算阈值"
                f"（0/{boundary['personas_checked']} 人跨越，预算敏感画像 2500 元仍被 2599 元超出），导致自然语言未形成预算边界翻转。"
            )
    if "false_benefit" in audits:
        lex = audits["false_benefit"]["false_benefit_lexical_audit"]
        findings.append(
            f"错误补贴存在词面正向污染：方案 B {lex['variant_b_records']} 条回答中 {lex['conflict_cue_hits']} 条指出了事实冲突，"
            f"同时有 {lex['conditional_positive_cue_hits']} 条包含“如果真减/低于预算愿意考虑”等正向假设短语，在塌缩的英文偏置向量空间中被误判为高意向。"
        )
    return {
        "report_version": "ssr-root-cause-audit-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_status": "diagnostic_root_cause_audit",
        "controls_audited": sorted(audits),
        "aggregate_summary": {
            "mean_polar_cosine_l1_l5": mean_polar,
            "mean_similarity_spread": mean_spread,
            "mean_anchor_set_disagreement": mean_disagreement,
            "health_flags": all_flags,
        },
        "root_cause_findings": findings,
        "controls": audits,
        "recommended_next_checks": [
            "使用中文强向量模型（如 BGE-M3 或 Qwen3-Embedding）运行 python -m marketbench.ssr_diagnostics benchmark-embedding 对比 zh-v0.1 与 zh-v0.2 锚点",
            "在 60 条中文语义压测集上运行 python -m marketbench.ssr_diagnostics compare-direct-vs-ssr 对比直接评分与 SSR",
            "重设价格控制区间使其明确跨越目标人群预算阈值（例如 2999→2399 元跨越 2500 元预算）并验证单调方向",
        ],
    }


def evaluate_scored_corpus(corpus: dict[str, Any], scores_by_id: dict[str, float]) -> dict[str, Any]:
    items = corpus["items"]
    expected = np.asarray([float(item["expected_level"]) for item in items], dtype=float)
    predicted = np.asarray([float(scores_by_id[item["id"]]) for item in items], dtype=float)
    rounded = np.clip(np.rint(predicted), 1, 5)
    in_range = [item["acceptable_range"][0] <= float(scores_by_id[item["id"]]) <= item["acceptable_range"][1] for item in items]
    rho = float(spearmanr(expected, predicted).statistic)
    if not np.isfinite(rho):
        rho = 0.0
    per_category: dict[str, dict[str, Any]] = {}
    for category in corpus["categories"]:
        cat_items = [item for item in items if item["category"] == category]
        cat_exp = np.asarray([float(item["expected_level"]) for item in cat_items], dtype=float)
        cat_pred = np.asarray([float(scores_by_id[item["id"]]) for item in cat_items], dtype=float)
        cat_hits = [item["acceptable_range"][0] <= float(scores_by_id[item["id"]]) <= item["acceptable_range"][1] for item in cat_items]
        per_category[category] = {
            "count": len(cat_items),
            "expected_mean": float(cat_exp.mean()),
            "predicted_mean": float(cat_pred.mean()),
            "mae": float(np.abs(cat_pred - cat_exp).mean()),
            "within_acceptable_range_rate": float(np.mean(cat_hits)),
        }
    contrastive_results = []
    for pair in corpus.get("contrastive_expectations", []):
        higher = per_category[pair["higher"]]["predicted_mean"]
        lower = per_category[pair["lower"]]["predicted_mean"]
        contrastive_results.append({
            **pair,
            "higher_mean": higher,
            "lower_mean": lower,
            "gap": higher - lower,
            "passed": higher > lower + 0.5,
        })
    return {
        "items": len(items),
        "spearman_rho": rho,
        "mae": float(np.abs(predicted - expected).mean()),
        "exact_rounded_accuracy": float(np.mean(rounded == expected)),
        "within_acceptable_range_rate": float(np.mean(in_range)),
        "predicted_std": float(predicted.std()),
        "predicted_min": float(predicted.min()),
        "predicted_max": float(predicted.max()),
        "contrastive_pass_count": sum(row["passed"] for row in contrastive_results),
        "contrastive_total": len(contrastive_results),
        "contrastive_expectations": contrastive_results,
        "by_category": per_category,
    }


async def benchmark_embedding(
    provider: Provider,
    anchor_version: str = "zh-v0.1",
    corpus_path: Path = DEFAULT_CORPUS,
    client: ModelClient | None = None,
) -> dict[str, Any]:
    corpus = load_corpus(corpus_path)
    anchors = anchor_sets_for(anchor_version)
    texts = [item["text"] for item in corpus["items"]]
    anchor_flat = [anchor for group in anchors for anchor in group]
    owned = client is None
    if owned:
        client = ModelClient(provider)
    try:
        vectors = await client.embed(texts + anchor_flat)
    finally:
        if owned:
            await client.client.aclose()
    response_vectors = vectors[:len(texts)]
    anchor_vectors = [vectors[len(texts) + i * 5:len(texts) + (i + 1) * 5] for i in range(len(anchors))]
    diagnostics = diagnose_ssr_run(response_vectors, anchor_vectors)
    scores_by_id = {}
    item_details = []
    for item, vector in zip(corpus["items"], response_vectors, strict=True):
        scored = score(vector, anchor_vectors, anchor_set_version=anchor_version)
        scores_by_id[item["id"]] = scored["expected_intent_score"]
        item_details.append({
            "id": item["id"],
            "category": item["category"],
            "expected_level": item["expected_level"],
            "acceptable_range": item["acceptable_range"],
            "predicted_score": scored["expected_intent_score"],
            "intent_distribution": scored["intent_distribution"],
        })
    metrics = evaluate_scored_corpus(corpus, scores_by_id)
    return {
        "task": "chinese_ssr_embedding_stress_test",
        "evaluation_status": "synthetic_engineering_stress_test",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "corpus_sha256": _sha256_file(corpus_path),
        "embedding_model": provider.embedding_model,
        "embedding_prefix": provider.embedding_prefix,
        "anchor_version": anchor_version,
        "ssr_diagnostics": diagnostics,
        "metrics": metrics,
        "items": item_details,
        "scope": corpus["scope"],
    }


async def score_direct_likert(
    provider: Provider,
    corpus_path: Path = DEFAULT_CORPUS,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    corpus = load_corpus(corpus_path)
    url = provider.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {provider.api_key}"} if provider.api_key else {}
    owned = http_client is None
    if owned:
        http_client = httpx.AsyncClient(timeout=provider.request_timeout_seconds)
    scores_by_id: dict[str, float] = {}
    prompt_tokens = 0
    completion_tokens = 0
    sem = asyncio.Semaphore(max(1, provider.max_concurrency))

    async def score_one(item: dict[str, Any]) -> tuple[dict[str, Any], int, int]:
        payload = {
            "model": provider.chat_model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": DIRECT_LIKERT_SYSTEM},
                {"role": "user", "content": item["text"]},
            ],
        }
        async with sem:
            response = await http_client.post(f"{url}/chat/completions", json=payload, headers=headers)
        response.raise_for_status()
        raw = response.json()
        usage = raw.get("usage") or {}
        pt = int(usage.get("prompt_tokens", 0))
        ct = int(usage.get("completion_tokens", 0))
        content = raw["choices"][0]["message"]["content"].strip()
        if "</think>" in content:
            content = content.split("</think>")[-1].strip()
        if content.startswith("```json"):
            content = content[7:].removesuffix("```").strip()
        elif content.startswith("```"):
            content = content[3:].removesuffix("```").strip()
        start, end = content.find("{"), content.rfind("}")
        if start != -1 and end > start:
            content = content[start:end + 1]
        parsed = json.loads(content)
        level = int(parsed["level"])
        if level not in (1, 2, 3, 4, 5):
            raise ValueError(f"直接评分超出 1～5：{level}")
        return (
            {
                "id": item["id"],
                "category": item["category"],
                "expected_level": item["expected_level"],
                "direct_level": level,
                "reason": parsed.get("reason", ""),
            },
            pt,
            ct,
        )

    try:
        results = await asyncio.gather(*(score_one(item) for item in corpus["items"]))
        details = []
        for detail, pt, ct in results:
            scores_by_id[detail["id"]] = float(detail["direct_level"])
            prompt_tokens += pt
            completion_tokens += ct
            details.append(detail)
    finally:
        if owned:
            await http_client.aclose()
    metrics = evaluate_scored_corpus(corpus, scores_by_id)
    return {
        "task": "chinese_direct_likert_stress_test",
        "evaluation_status": "synthetic_engineering_stress_test",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "corpus_sha256": _sha256_file(corpus_path),
        "chat_model": provider.chat_model,
        "metrics": metrics,
        "usage": {"calls": len(corpus["items"]), "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        "items": details,
        "scope": corpus["scope"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="MarketBench 中文 SSR 测量诊断与模型横向评测")
    sub = parser.add_subparsers(dest="command", required=True)

    audit_parser = sub.add_parser("audit-controls", help="审计已保存控制实验日志的向量塌缩与偏差根因")
    audit_parser.add_argument("--output", type=Path, default=ROOT / "reports" / "ssr-root-cause-audit.json")

    embed_parser = sub.add_parser("benchmark-embedding", help="在 60 条中文压测语料上评测 Embedding + 锚点组合")
    embed_parser.add_argument("--base-url", required=True)
    embed_parser.add_argument("--embedding-model", required=True)
    embed_parser.add_argument("--api-key", default="")
    embed_parser.add_argument("--prefix", default="")
    embed_parser.add_argument("--anchor-version", choices=("zh-v0.1", "zh-v0.2"), default="zh-v0.1")
    embed_parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    embed_parser.add_argument("--output", type=Path, required=True)

    direct_parser = sub.add_parser("compare-direct-vs-ssr", help="在同一 60 条语料上对比直接 Likert 评分与 SSR")
    direct_parser.add_argument("--base-url", required=True)
    direct_parser.add_argument("--chat-model", required=True)
    direct_parser.add_argument("--embedding-model", required=True)
    direct_parser.add_argument("--api-key", default="")
    direct_parser.add_argument("--embedding-prefix", default="")
    direct_parser.add_argument("--anchor-version", choices=("zh-v0.1", "zh-v0.2"), default="zh-v0.2")
    direct_parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    direct_parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()
    if args.command == "audit-controls":
        report = audit_all_controls()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(args.output)
    elif args.command == "benchmark-embedding":
        provider = Provider(base_url=args.base_url, chat_model="unused", embedding_model=args.embedding_model,
                            api_key=args.api_key, embedding_prefix=args.prefix)
        report = asyncio.run(benchmark_embedding(provider, args.anchor_version, args.corpus))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(args.output)
    else:
        provider = Provider(base_url=args.base_url, chat_model=args.chat_model, embedding_model=args.embedding_model,
                            api_key=args.api_key, embedding_prefix=args.embedding_prefix)
        ssr_report = asyncio.run(benchmark_embedding(provider, args.anchor_version, args.corpus))
        direct_report = asyncio.run(score_direct_likert(provider, args.corpus))
        combined = {
            "task": "chinese_direct_vs_ssr_comparison",
            "evaluation_status": "synthetic_engineering_stress_test",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "ssr": ssr_report,
            "direct_likert": direct_report,
            "comparison": {
                "spearman_ssr_minus_direct": ssr_report["metrics"]["spearman_rho"] - direct_report["metrics"]["spearman_rho"],
                "mae_direct_minus_ssr": direct_report["metrics"]["mae"] - ssr_report["metrics"]["mae"],
                "ssr_contrastive_pass": f"{ssr_report['metrics']['contrastive_pass_count']}/{ssr_report['metrics']['contrastive_total']}",
                "direct_contrastive_pass": f"{direct_report['metrics']['contrastive_pass_count']}/{direct_report['metrics']['contrastive_total']}",
            },
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(args.output)


if __name__ == "__main__":
    main()

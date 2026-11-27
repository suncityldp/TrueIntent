"""Checkpointed equal-call comparison on a frozen Upworthy headline subset."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from marketbench.creative import _metrics, fit_text_baseline, prepare_pairs, split_pairs


SOURCE = Path("data/upworthy/exploratory.csv")
BASE_URL = "http://127.0.0.1:1235/v1"
PERSONAS = [
    "a 25-year-old mobile social-media reader interested in entertainment and surprising stories",
    "a 40-year-old parent interested in family, health, and practical stories",
    "a 65-year-old reader interested in public affairs and human-interest stories",
]
SYSTEM = "Choose the English headline you would be more likely to click in a social-media feed. The two headlines use the same image. Base the choice only on the headline text; do not assume the article contents. Return exactly one JSON object with a single field choice whose value is A or B."


def prompt(row, order, persona):
    first, second = (row.headline_a, row.headline_b) if order == "ab" else (row.headline_b, row.headline_a)
    role = f"Reader profile: {persona}\n" if persona else ""
    return f"{role}Headline A: {first}\nHeadline B: {second}\nWhich would you click?"


def majority(choices):
    return sum(choice == "a" for choice in choices) >= 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=Path("reports/upworthy-llm-pilot-protocol.json"))
    args = parser.parse_args()
    protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
    calls_path = Path(protocol.get("calls_file", "data/upworthy/llm-consumer-calls.jsonl"))
    report_path = Path(protocol.get("report_file", "reports/upworthy-llm-pilot.json"))
    pair_count = protocol.get("pair_count", protocol.get("pilot_pair_count"))
    selection_offset = protocol.get("selection_offset", 0)
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != protocol["dataset_sha256"]:
        raise ValueError("Upworthy 数据版本与冻结协议不一致")
    pairs, _ = prepare_pairs(pd.read_csv(SOURCE))
    train, holdout = split_pairs(pairs)
    if not (1 <= pair_count and selection_offset + pair_count <= len(holdout)):
        raise ValueError("试跑组数超出留出集")
    selected = holdout.iloc[np.random.default_rng(42).permutation(len(holdout))[selection_offset:selection_offset + pair_count]].copy()
    existing = {}
    if calls_path.exists():
        for line in calls_path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record["protocol_version"] == protocol["protocol_version"]:
                key = (record["test_id"], record["condition"], record["repetition"])
                if key in existing:
                    raise ValueError(f"重复的 Upworthy 断点记录：{key}")
                existing[key] = record

    with httpx.Client(timeout=120) as client, calls_path.open("a", encoding="utf-8") as output:
        for row in selected.itertuples(index=False):
            for repetition in range(3):
                order = "ab" if (int(hashlib.sha256(f"{row.test_id}:{repetition}".encode()).hexdigest(), 16) % 2 == 0) else "ba"
                for condition, persona in (("no_persona", None), ("synthetic_persona", PERSONAS[repetition])):
                    key = (row.test_id, condition, repetition)
                    if key in existing:
                        saved = existing[key]
                        if saved["system"] != SYSTEM or saved["user"] != prompt(row, saved["order"], persona) or saved["order"] != order:
                            raise ValueError(f"Upworthy 断点记录与冻结提示不一致：{key}")
                        continue
                    user = prompt(row, order, persona)
                    payload = {"model": protocol["chat_model"], "temperature": protocol["temperature"], "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}
                    started = time.perf_counter()
                    response = client.post(f"{BASE_URL}/chat/completions", json=payload)
                    response.raise_for_status()
                    elapsed = time.perf_counter() - started
                    raw = response.json()
                    answer = raw["choices"][0]["message"]["content"].strip()
                    parsed = json.loads(answer)
                    if parsed["choice"] not in ("A", "B"):
                        raise ValueError(f"模型选择无效：{answer}")
                    canonical_choice = "a" if (parsed["choice"] == "A") == (order == "ab") else "b"
                    record = {
                        "protocol_version": protocol["protocol_version"], "test_id": row.test_id,
                        "condition": condition, "repetition": repetition, "order": order,
                        "system": SYSTEM, "user": user, "answer": answer,
                        "canonical_choice": canonical_choice,
                        "finish_reason": raw["choices"][0].get("finish_reason"),
                        "usage": raw.get("usage"), "latency_seconds": elapsed,
                    }
                    output.write(json.dumps(record, ensure_ascii=False) + "\n")
                    output.flush()
                    existing[key] = record

    decisions = {"single_no_persona": [], "repeated_no_persona": [], "synthetic_persona_panel": []}
    for row in selected.itertuples(index=False):
        no_persona = [existing[(row.test_id, "no_persona", repetition)]["canonical_choice"] for repetition in range(3)]
        personas = [existing[(row.test_id, "synthetic_persona", repetition)]["canonical_choice"] for repetition in range(3)]
        decisions["single_no_persona"].append(no_persona[0] == "a")
        decisions["repeated_no_persona"].append(majority(no_persona))
        decisions["synthetic_persona_panel"].append(majority(personas))

    traditional_baselines = {
        "shorter_headline": _metrics(selected, selected["headline_a"].str.len().to_numpy() <= selected["headline_b"].str.len().to_numpy()),
        "pairwise_tfidf_logistic": _metrics(selected, fit_text_baseline(train)(selected)),
    }
    embedding_report = json.loads(Path("reports/upworthy-embedding-baseline.json").read_text(encoding="utf-8"))
    if embedding_report["dataset_sha256"] != protocol["dataset_sha256"] or embedding_report["train_pairs"] != len(train):
        raise ValueError("标题向量基线与当前 Upworthy 数据或划分不一致")
    with np.load(embedding_report["embedding_cache"]) as cache:
        cached_headlines = cache["headlines"].tolist()
        cached_vectors = cache["vectors"]
    if set(cached_headlines) != set(pd.concat([pairs["headline_a"], pairs["headline_b"]])):
        raise ValueError("标题向量缓存与当前 Upworthy 标题不一致")
    by_headline = dict(zip(cached_headlines, cached_vectors))

    def embedding_difference(rows):
        return np.stack([by_headline[a] - by_headline[b] for a, b in zip(rows["headline_a"], rows["headline_b"])])

    train_delta = train["clicks_a"] / train["impressions_a"] - train["clicks_b"] / train["impressions_b"]
    non_tie = train_delta != 0
    labels = (train_delta.loc[non_tie] > 0).astype(int)
    x_embedding = embedding_difference(train.loc[non_tie])
    embedding_model = LogisticRegression(fit_intercept=False, max_iter=1000)
    embedding_model.fit(np.concatenate([x_embedding, -x_embedding]), np.r_[labels, 1 - labels])
    traditional_baselines["pairwise_embedding_logistic"] = _metrics(
        selected, embedding_model.predict_proba(embedding_difference(selected))[:, 1] >= 0.5
    )

    rate_a = selected["clicks_a"].to_numpy() / selected["impressions_a"].to_numpy()
    rate_b = selected["clicks_b"].to_numpy() / selected["impressions_b"].to_numpy()
    regret = lambda choose: np.maximum(rate_a, rate_b) - np.where(choose, rate_a, rate_b)
    gain = 100 * (regret(decisions["repeated_no_persona"]) - regret(decisions["synthetic_persona_panel"]))
    bootstrap_rng = np.random.default_rng(42)
    bootstrap = [float(gain[bootstrap_rng.integers(0, len(gain), len(gain))].mean()) for _ in range(2000)]
    call_records = [existing[(row.test_id, condition, repetition)] for row in selected.itertuples(index=False) for repetition in range(3) for condition in ("no_persona", "synthetic_persona")]
    usage_by_condition = {
        condition: {
            "calls": sum(record["condition"] == condition for record in call_records),
            "prompt_tokens": sum(record["usage"]["prompt_tokens"] for record in call_records if record["condition"] == condition),
            "completion_tokens": sum(record["usage"]["completion_tokens"] for record in call_records if record["condition"] == condition),
            "latency_seconds": sum(record["latency_seconds"] for record in call_records if record["condition"] == condition),
        }
        for condition in ("no_persona", "synthetic_persona")
    }
    report = {
        "protocol": str(args.protocol), "dataset_sha256": protocol["dataset_sha256"],
        "holdout_pairs": len(holdout), "evaluated_pairs": len(selected),
        "selected_test_ids": selected["test_id"].tolist(),
        "chat_model": protocol["chat_model"], "temperature": protocol["temperature"],
        "embedding_baseline_model": embedding_report["embedding_model"],
        "embedding_baseline_task_prefix": embedding_report["embedding_task_prefix"],
        "baselines": {**traditional_baselines, **{name: _metrics(selected, np.asarray(choose)) for name, choose in decisions.items()}},
        "random_expected_regret_pp": float(50 * np.abs(rate_a - rate_b).mean()),
        "persona_vs_repeated_regret_gain_pp": float(gain.mean()),
        "paired_bootstrap_95pct_interval_pp": np.quantile(bootstrap, [0.025, 0.975]).tolist(),
        "calls_by_condition": {condition: 3 * len(selected) for condition in ("no_persona", "synthetic_persona")},
        "usage_by_condition": usage_by_condition,
        "total_calls": len(call_records),
        "total_prompt_tokens": sum(record["usage"]["prompt_tokens"] for record in call_records),
        "total_completion_tokens": sum(record["usage"]["completion_tokens"] for record in call_records),
        "total_latency_seconds": sum(record["latency_seconds"] for record in call_records),
        "calls_file": str(calls_path), "evaluation_status": protocol.get("evaluation_status", "exploratory_pilot"),
        "scope": protocol["limitations"],
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("evaluated_pairs", "total_calls", "baselines", "persona_vs_repeated_regret_gain_pp", "usage_by_condition")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

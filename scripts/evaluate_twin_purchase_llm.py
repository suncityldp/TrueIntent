"""Frozen local-LLM comparison on repeated Twin product purchase questions."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split


DATA = Path("data/twin")
PROTOCOL = Path("reports/twin-purchase-llm-protocol.json")
CALLS = Path("data/twin/purchase-llm-calls.jsonl")
REPORT = Path("reports/twin-purchase-llm.json")
BASE_URL = "http://127.0.0.1:1235/v1"
SYSTEM = "Predict how this survey participant would answer the purchase question. Return exactly one JSON object: {\"answer\": 1} or {\"answer\": 2}. Option 1 means yes; option 2 means no. Do not include explanation."


def load_data():
    paths = {name: DATA / name for name in ("wave1_3_response.csv", "wave4_response.csv", "question_catalog.json")}
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}
    earlier = pd.read_csv(paths["wave1_3_response.csv"], dtype=str).set_index("pid")
    later = pd.read_csv(paths["wave4_response.csv"], dtype=str).set_index("pid")
    catalog = {entry["QuestionID"]: entry for entry in json.loads(paths["question_catalog.json"].read_text(encoding="utf-8"))}
    _, test_ids = train_test_split(later.index.to_numpy(), test_size=0.25, random_state=42)
    return hashes, earlier, later, catalog, test_ids


def valid_answer(value):
    return value in ("1", "2")


def freeze():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    hashes, earlier, later, catalog, test_ids = load_data()
    question_ids = [f"QID9_{i}" for i in range(1, 41)]
    rng = np.random.default_rng(20261128)
    shuffled = rng.permutation(question_ids).tolist()
    target_ids, context_ids = shuffled[:6], shuffled[6:14]
    eligible = [pid for pid in test_ids if all(valid_answer(earlier.at[pid, qid]) and valid_answer(later.at[pid, qid]) for qid in target_ids + context_ids)]
    participants = rng.permutation(eligible)[:24].tolist()
    protocol = {
        "protocol_version": "twin-purchase-llm-v1", "source": "https://huggingface.co/datasets/LLM-Digital-Twin/Twin-2K-500",
        "source_file_sha256": hashes, "split": "participant-disjoint wave4 25% holdout, seed 42",
        "selection_seed": 20261128, "participant_ids": participants, "target_question_ids": target_ids, "profile_question_ids": context_ids,
        "conditions": ["no_profile", "other_early_purchase_answers"],
        "call_order": "conditions alternate by SHA-256(pid:question_id) parity",
        "chat_model": "qwen3.8-27b-gsq-rco", "temperature": 0.7, "calls_file": str(CALLS), "report_file": str(REPORT),
        "primary_metric": "mean participant exact-answer accuracy across six repeated product purchase questions",
        "planned_calls": len(participants) * len(target_ids) * 2,
        "scope": "US grocery product purchase survey retest; prior answer to the target question is hidden from model prompts; exploratory pilot",
    }
    if not participants or len(participants) != 24 or any(catalog[qid]["QuestionType"] != "MC" for qid in target_ids + context_ids):
        raise ValueError("冻结协议无法取得完整的购买问卷样本")
    PROTOCOL.write_text(json.dumps(protocol, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"participants": len(participants), "targets": target_ids, "context": context_ids, "calls": protocol["planned_calls"]}))


def format_prompt(pid, target, profile_ids, earlier, catalog, with_profile):
    lines = []
    if with_profile:
        lines.append("Earlier answers by this participant to other product purchase questions:")
        for qid in profile_ids:
            answer = earlier.at[pid, qid]
            lines.append(f"{qid}: {catalog[qid]['QuestionText']} Answer: {answer} ({'yes' if answer == '1' else 'no'})")
    lines.extend((f"Current question: {catalog[target]['QuestionText']}", "Options: 1 = yes, I would purchase; 2 = no, I would not purchase."))
    return "\n".join(lines)


def evaluate():
    protocol_bytes = PROTOCOL.read_bytes()
    protocol = json.loads(protocol_bytes)
    hashes, earlier, later, catalog, test_ids = load_data()
    if hashes != protocol["source_file_sha256"] or not set(protocol["participant_ids"]) <= set(test_ids):
        raise ValueError("源文件或留出参与者与冻结协议不一致")
    targets = protocol["target_question_ids"]
    profile_ids = protocol["profile_question_ids"]
    if set(targets) & set(profile_ids):
        raise ValueError("画像题和待预测题不能重叠")
    expected_keys = {(pid, target, condition) for pid in protocol["participant_ids"] for target in targets for condition in protocol["conditions"]}
    if len(expected_keys) != protocol["planned_calls"]:
        raise ValueError("冻结协议的调用键不唯一或调用预算不一致")
    existing = {}
    if CALLS.exists():
        for line in CALLS.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record["protocol_version"] != protocol["protocol_version"]:
                raise ValueError("Twin 断点记录与冻结协议版本不一致")
            key = (record["pid"], record["question_id"], record["condition"])
            if key not in expected_keys:
                raise ValueError(f"Twin 断点记录不属于冻结任务：{key}")
            if key in existing:
                raise ValueError(f"重复的 Twin 断点记录：{key}")
            existing[key] = record
    with httpx.Client(timeout=300) as client, CALLS.open("a", encoding="utf-8") as output:
        for pid in protocol["participant_ids"]:
            for target in targets:
                condition_order = protocol["conditions"] if int(hashlib.sha256(f"{pid}:{target}".encode()).hexdigest(), 16) % 2 == 0 else list(reversed(protocol["conditions"]))
                for condition in condition_order:
                    key = (pid, target, condition)
                    if key in existing:
                        saved = existing[key]
                        expected_user = format_prompt(pid, target, profile_ids, earlier, catalog, condition == "other_early_purchase_answers")
                        if saved["system"] != SYSTEM or saved["user"] != expected_user:
                            raise ValueError(f"Twin 断点记录与冻结提示不一致：{key}")
                        continue
                    user = format_prompt(pid, target, profile_ids, earlier, catalog, condition == "other_early_purchase_answers")
                    payload = {"model": protocol["chat_model"], "temperature": protocol["temperature"], "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}
                    started = time.perf_counter()
                    response = client.post(f"{BASE_URL}/chat/completions", json=payload)
                    response.raise_for_status()
                    elapsed = time.perf_counter() - started
                    raw = response.json()
                    answer = raw["choices"][0]["message"]["content"].strip()
                    if str(json.loads(answer)["answer"]) not in ("1", "2"):
                        raise ValueError(f"Twin 模型答案无效：{pid}/{target}/{condition}: {answer}")
                    record = {"protocol_version": protocol["protocol_version"], "pid": pid, "question_id": target, "condition": condition,
                              "system": SYSTEM, "user": user, "answer": answer, "finish_reason": raw["choices"][0].get("finish_reason"),
                              "usage": raw.get("usage"), "latency_seconds": elapsed}
                    output.write(json.dumps(record, ensure_ascii=False) + "\n")
                    output.flush()
                    existing[key] = record
    results = {condition: [] for condition in protocol["conditions"]}
    predicted_yes = {condition: 0 for condition in protocol["conditions"]}
    observed_yes = 0
    earlier_scores = []
    for pid in protocol["participant_ids"]:
        earlier_scores.append(np.mean([earlier.at[pid, target] == later.at[pid, target] for target in targets]))
        observed_yes += sum(later.at[pid, target] == "1" for target in targets)
        for condition in results:
            scores = []
            for target in targets:
                record = existing[(pid, target, condition)]
                answer = str(json.loads(record["answer"])["answer"])
                if answer not in ("1", "2"):
                    raise ValueError(f"无效模型答案：{pid}/{target}/{condition}: {record['answer']}")
                predicted_yes[condition] += answer == "1"
                scores.append(answer == later.at[pid, target])
            results[condition].append(np.mean(scores))
    no_profile = np.array(results["no_profile"])
    profile = np.array(results["other_early_purchase_answers"])
    training = later.drop(index=test_ids)
    modes = {target: training[target].mode().iloc[0] for target in targets}
    mode_scores = [np.mean([modes[target] == later.at[pid, target] for target in targets]) for pid in protocol["participant_ids"]]
    rng = np.random.default_rng(20261128)
    samples = rng.integers(0, len(profile), size=(10000, len(profile)))
    difference = (profile - no_profile)[samples].mean(axis=1)
    resources = {}
    for condition in results:
        records = [record for record in existing.values() if record["condition"] == condition]
        resources[condition] = {"calls": len(records), "prompt_tokens": sum(record["usage"]["prompt_tokens"] for record in records),
                                "completion_tokens": sum(record["usage"]["completion_tokens"] for record in records),
                                "latency_seconds": sum(record["latency_seconds"] for record in records)}
    report = {"protocol_version": protocol["protocol_version"], "protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
              "calls_file_sha256": hashlib.sha256(CALLS.read_bytes()).hexdigest(), "source_file_sha256": hashes,
              "participants": len(profile), "target_questions": len(targets), "test_answer_cells": len(profile) * len(targets),
              "observed_yes_count": observed_yes, "observed_yes_rate": observed_yes / (len(profile) * len(targets)),
              "predicted_yes_count": predicted_yes,
              "predicted_yes_rate": {condition: count / (len(profile) * len(targets)) for condition, count in predicted_yes.items()},
              "participant_macro_accuracy": {condition: float(np.mean(scores)) for condition, scores in results.items()},
              "training_population_question_mode_accuracy": float(np.mean(mode_scores)),
              "own_earlier_target_answer_accuracy": float(np.mean(earlier_scores)),
              "profile_minus_no_profile_95pct_participant_bootstrap_interval": np.quantile(difference, [0.025, 0.975]).tolist(),
              "resources": resources, "status": "exploratory", "scope": protocol["scope"]}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    freeze() if args.freeze else evaluate()

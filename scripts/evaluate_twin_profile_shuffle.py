"""Frozen prompt-level profile shuffle on the original Twin holdout cells."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import httpx
import numpy as np

from scripts.evaluate_twin_purchase_llm import BASE_URL, CALLS as ORIGINAL_CALLS, PROTOCOL as ORIGINAL_PROTOCOL
from scripts.evaluate_twin_purchase_llm import SYSTEM, format_prompt, load_data


PROTOCOL = Path("reports/twin-profile-shuffle-protocol.json")
CALLS = Path("data/twin/profile-shuffle-calls.jsonl")
REPORT = Path("reports/twin-profile-shuffle.json")
ORIGINAL_REPORT = Path("reports/twin-purchase-llm.json")


def freeze():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    original_bytes = ORIGINAL_PROTOCOL.read_bytes()
    original = json.loads(original_bytes)
    prior = json.loads(ORIGINAL_REPORT.read_text(encoding="utf-8"))
    if hashlib.sha256(original_bytes).hexdigest() != prior["protocol_sha256"] or hashlib.sha256(ORIGINAL_CALLS.read_bytes()).hexdigest() != prior["calls_file_sha256"]:
        raise ValueError("Twin 原始协议或模型调用与首轮报告不一致")
    hashes, _, _, _, test_ids = load_data()
    if hashes != prior["source_file_sha256"] or not set(original["participant_ids"]) <= set(test_ids):
        raise ValueError("Twin 来源数据或留出参与者与首轮报告不一致")
    participants = original["participant_ids"]
    ordered = np.random.default_rng(20261129).permutation(participants).tolist()
    donors = {ordered[index]: ordered[(index + 1) % len(ordered)] for index in range(len(ordered))}
    protocol = {
        "protocol_version": "twin-profile-shuffle-v1",
        "original_protocol_sha256": prior["protocol_sha256"],
        "original_calls_sha256": prior["calls_file_sha256"],
        "source_file_sha256": hashes,
        "participant_ids": participants,
        "target_question_ids": original["target_question_ids"],
        "profile_question_ids": original["profile_question_ids"],
        "donor_map": donors,
        "donor_permutation_seed": 20261129,
        "chat_model": original["chat_model"],
        "temperature": original["temperature"],
        "planned_calls": len(participants) * len(original["target_question_ids"]),
        "primary_metric": "participant-macro exact-answer accuracy of swapped-profile minus own-profile prompts on the same held-out cells",
        "analysis_unit": "participant; six target questions per participant",
        "calls_file": str(CALLS),
        "report_file": str(REPORT),
        "scope": "US grocery purchase survey retest; prompt-level other-person profile swap, not Chinese appliance purchase or paid conversion",
    }
    if len(set(donors.values())) != len(participants) or any(pid == donor for pid, donor in donors.items()):
        raise ValueError("画像来源置乱不是无自配的一一映射")
    PROTOCOL.write_text(json.dumps(protocol, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"participants": len(participants), "targets": len(protocol["target_question_ids"]), "calls": protocol["planned_calls"]}))


def evaluate():
    protocol_bytes = PROTOCOL.read_bytes()
    protocol = json.loads(protocol_bytes)
    prior = json.loads(ORIGINAL_REPORT.read_text(encoding="utf-8"))
    hashes, earlier, later, catalog, test_ids = load_data()
    if hashes != protocol["source_file_sha256"] or not set(protocol["participant_ids"]) <= set(test_ids):
        raise ValueError("Twin 来源数据或留出参与者与置乱协议不一致")
    if hashlib.sha256(ORIGINAL_PROTOCOL.read_bytes()).hexdigest() != protocol["original_protocol_sha256"] or hashlib.sha256(ORIGINAL_CALLS.read_bytes()).hexdigest() != protocol["original_calls_sha256"]:
        raise ValueError("Twin 原始协议或调用发生变化")
    if prior["protocol_sha256"] != protocol["original_protocol_sha256"] or prior["calls_file_sha256"] != protocol["original_calls_sha256"]:
        raise ValueError("Twin 首轮报告与置乱协议不一致")
    participants = protocol["participant_ids"]
    targets = protocol["target_question_ids"]
    profile_ids = protocol["profile_question_ids"]
    donors = protocol["donor_map"]
    if set(donors) != set(participants) or set(donors.values()) != set(participants) or any(pid == donor for pid, donor in donors.items()) or set(targets) & set(profile_ids):
        raise ValueError("画像置乱映射或题目集合无效")
    expected = {(pid, target) for pid in participants for target in targets}
    if len(expected) != protocol["planned_calls"]:
        raise ValueError("画像置乱调用数量与冻结协议不一致")

    attempts = {}
    if CALLS.exists():
        for line in CALLS.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            key = (record["pid"], record["question_id"])
            if key not in expected or record["protocol_sha256"] != hashlib.sha256(protocol_bytes).hexdigest():
                raise ValueError(f"画像置乱检查点不属于冻结任务：{key}")
            previous = attempts.setdefault(key, [])
            if record["attempt"] != len(previous) + 1 or previous and previous[-1]["status"] == "ok":
                raise ValueError(f"画像置乱尝试顺序无效：{key}")
            previous.append(record)

    with httpx.Client(timeout=300) as client, CALLS.open("a", encoding="utf-8") as output:
        for pid in participants:
            for target in targets:
                key = (pid, target)
                user = format_prompt(donors[pid], target, profile_ids, earlier, catalog, True)
                previous = attempts.get(key, [])
                if previous:
                    if any(record["system"] != SYSTEM or record["user"] != user for record in previous):
                        raise ValueError(f"画像置乱检查点提示不一致：{key}")
                    if previous[-1]["status"] == "ok":
                        continue
                record = {"protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(), "pid": pid, "donor_pid": donors[pid], "question_id": target,
                          "attempt": len(previous) + 1, "system": SYSTEM, "user": user}
                payload = {"model": protocol["chat_model"], "temperature": protocol["temperature"], "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]}
                started = time.perf_counter()
                try:
                    response = client.post(f"{BASE_URL}/chat/completions", json=payload)
                    response.raise_for_status()
                    raw = response.json()
                    record["answer"] = raw["choices"][0]["message"]["content"].strip()
                    record["usage"] = raw.get("usage")
                    record["finish_reason"] = raw["choices"][0].get("finish_reason")
                    if str(json.loads(record["answer"])["answer"]) not in ("1", "2"):
                        raise ValueError("回答必须为 1 或 2")
                    record["status"] = "ok"
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
                    record.update(status="failed", error=str(exc))
                record["latency_seconds"] = time.perf_counter() - started
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                output.flush()
                attempts.setdefault(key, []).append(record)

    incomplete = [key for key in expected if not attempts.get(key) or attempts[key][-1]["status"] != "ok"]
    if incomplete:
        raise RuntimeError(f"画像置乱尚有 {len(incomplete)} 个目标调用未成功；原始尝试已保存，可重跑同一命令")

    original = {}
    for line in ORIGINAL_CALLS.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        original[(record["pid"], record["question_id"], record["condition"])] = str(json.loads(record["answer"])["answer"])
    truth = np.asarray([[later.at[pid, target] for target in targets] for pid in participants])
    own = np.asarray([[original[(pid, target, "other_early_purchase_answers")] for target in targets] for pid in participants])
    none = np.asarray([[original[(pid, target, "no_profile")] for target in targets] for pid in participants])
    swapped = np.asarray([[str(json.loads(attempts[(pid, target)][-1]["answer"])["answer"]) for target in targets] for pid in participants])
    accuracy = {"no_profile": (none == truth).mean(axis=1), "own_profile": (own == truth).mean(axis=1), "swapped_profile": (swapped == truth).mean(axis=1)}
    if not np.isclose(accuracy["no_profile"].mean(), prior["participant_macro_accuracy"]["no_profile"]) or not np.isclose(accuracy["own_profile"].mean(), prior["participant_macro_accuracy"]["other_early_purchase_answers"]):
        raise ValueError("原画像或无画像准确率与首轮报告不一致")
    rng = np.random.default_rng(20261129)
    samples = rng.integers(0, len(participants), size=(10000, len(participants)))
    difference = accuracy["swapped_profile"] - accuracy["own_profile"]
    records = [record for history in attempts.values() for record in history]
    report = {
        "protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
        "original_protocol_sha256": protocol["original_protocol_sha256"],
        "original_calls_sha256": protocol["original_calls_sha256"],
        "calls_file_sha256": hashlib.sha256(CALLS.read_bytes()).hexdigest(),
        "source_file_sha256": hashes,
        "participants": len(participants),
        "questions_per_participant": len(targets),
        "test_answer_cells": len(expected),
        "donor_map": donors,
        "participant_macro_accuracy": {name: float(value.mean()) for name, value in accuracy.items()},
        "predicted_yes_rate": {"no_profile": float(np.mean(none == "1")), "own_profile": float(np.mean(own == "1")), "swapped_profile": float(np.mean(swapped == "1"))},
        "swapped_minus_own_accuracy": float(difference.mean()),
        "swapped_minus_own_95pct_participant_bootstrap_interval": np.quantile(difference[samples].mean(axis=1), [0.025, 0.975]).tolist(),
        "resources": {"attempted_calls": len(records), "successful_cells": len(expected),
                      "prompt_tokens_reported": sum((record.get("usage") or {}).get("prompt_tokens", 0) for record in records),
                      "completion_tokens_reported": sum((record.get("usage") or {}).get("completion_tokens", 0) for record in records),
                      "latency_seconds": sum(record["latency_seconds"] for record in records)},
        "evaluation_status": "exploratory_prompt_profile_shuffle",
        "scope": protocol["scope"],
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"test_answer_cells": report["test_answer_cells"], "participant_macro_accuracy": report["participant_macro_accuracy"], "swapped_minus_own_accuracy": report["swapped_minus_own_accuracy"], "resources": report["resources"]}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    freeze() if args.freeze else evaluate()

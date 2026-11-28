"""Post-hoc participant matching control for frozen Twin profile predictions."""

import hashlib
import json
from pathlib import Path

import numpy as np

from evaluate_twin_purchase_llm import load_data


PROTOCOL = Path("reports/twin-purchase-llm-protocol.json")
CALLS = Path("data/twin/purchase-llm-calls.jsonl")
PRIOR = Path("reports/twin-purchase-llm.json")
REPORT = Path("reports/twin-profile-prediction-permutation.json")


def main():
    protocol_bytes = PROTOCOL.read_bytes()
    protocol = json.loads(protocol_bytes)
    prior = json.loads(PRIOR.read_text(encoding="utf-8"))
    calls_bytes = CALLS.read_bytes()
    if hashlib.sha256(protocol_bytes).hexdigest() != prior["protocol_sha256"] or hashlib.sha256(calls_bytes).hexdigest() != prior["calls_file_sha256"]:
        raise ValueError("Twin 冻结协议或原始调用与首轮报告不一致")
    hashes, _, later, _, test_ids = load_data()
    if hashes != prior["source_file_sha256"] or not set(protocol["participant_ids"]) <= set(test_ids):
        raise ValueError("Twin 原始数据或留出参与者与首轮报告不一致")

    target_ids = protocol["target_question_ids"]
    participant_ids = protocol["participant_ids"]
    answers = {}
    for line in calls_bytes.splitlines():
        record = json.loads(line)
        if record["condition"] != "other_early_purchase_answers":
            continue
        key = (record["pid"], record["question_id"])
        if key in answers:
            raise ValueError(f"Twin 画像调用键重复：{key}")
        answers[key] = str(json.loads(record["answer"])["answer"])
    expected = {(pid, question) for pid in participant_ids for question in target_ids}
    if set(answers) != expected:
        raise ValueError("Twin 画像预测与冻结参与者、问题不一致")

    predicted = np.asarray([[answers[(pid, question)] for question in target_ids] for pid in participant_ids])
    observed = np.asarray([[later.at[pid, question] for question in target_ids] for pid in participant_ids])
    actual_accuracy = float(np.mean(predicted == observed))
    if not np.isclose(actual_accuracy, prior["participant_macro_accuracy"]["other_early_purchase_answers"]):
        raise ValueError("Twin 原始画像准确率与首轮报告不一致")
    rng = np.random.default_rng(20261128)
    repetitions = 10000
    shuffled_accuracy = np.empty(repetitions)
    for iteration in range(repetitions):
        shuffled = np.column_stack([predicted[rng.permutation(len(participant_ids)), j] for j in range(len(target_ids))])
        shuffled_accuracy[iteration] = np.mean(shuffled == observed)
    report = {
        "protocol_sha256": prior["protocol_sha256"],
        "calls_file_sha256": prior["calls_file_sha256"],
        "source_file_sha256": hashes,
        "participants": len(participant_ids),
        "questions_per_participant": len(target_ids),
        "observed_profile_accuracy": actual_accuracy,
        "question_stratified_permuted_mean_accuracy": float(shuffled_accuracy.mean()),
        "question_stratified_permuted_95pct_interval": np.quantile(shuffled_accuracy, [0.025, 0.975]).tolist(),
        "permuted_accuracy_at_least_observed_fraction": float(np.mean(shuffled_accuracy >= actual_accuracy)),
        "permutations": repetitions,
        "seed": 20261128,
        "evaluation_status": "exploratory_posthoc_matching_control",
        "interpretation": "置乱已生成的画像预测与参与者对应关系，不重新向模型输入置乱画像；只检验当前留出样本的预测是否携带可见的个体匹配信息",
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()

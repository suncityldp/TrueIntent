"""OPeRA filtered action next-step baseline on the published session split."""

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq


REVISION = "6f26a2c5cc69084f1714e39db9776e61791344d6"
FILES = {
    "action/test-00000-of-00001.parquet": "3ee80ccfb8d1b37fb8688090ff287c90e2aaeade55d2f03b073279d6865a6159",
    "action/train-00000-of-00002.parquet": "53cde6a1876c76de6a7cd77eaab59f2dc9da21491a92268a991bc4d9ab72e4e9",
    "action/train-00001-of-00002.parquet": "7a284138af6d3c9f76f4c0debc1891a0627cea3fc367d01ea2a1ebcaae2ac515",
    "session/test/test.parquet": "5b9f831b7a6fbcd44943907cc8bcfe98b5301bfc5bf14d47f26974df39206207",
    "session/train/train.parquet": "4cc0ee00cd0153e8767b5d0061abf1163290d6e0a90bb203eaf474a6361793e1",
    "user/test/test.parquet": "da898c66441d8fa36e7a433984be5ad300e1a788e79b7a9040f58a412fb446d0",
    "user/train/train.parquet": "34d1d73f80248e8fea59a7cfe6041da80311f9fd502700548eed7bdbd1fee0f6",
}


def event_label(action_type: str, click_type: str | None) -> str:
    if action_type == "click":
        if not click_type:
            raise ValueError("click 动作缺少 click_type")
        return click_type
    if action_type in {"input", "terminate"} and click_type is None:
        return action_type
    raise ValueError(f"未知动作及类型组合：{action_type}, {click_type}")


def sequences(path: Path, split: str) -> tuple[dict[str, list[str]], set[str], set[str], Counter]:
    users = set(pq.read_table(path / f"user/{split}/{split}.parquet", columns=["user_id"])["user_id"].to_pylist())
    sessions = pq.read_table(path / f"session/{split}/{split}.parquet", columns=["session_id", "user_id", "action_count"]).to_pydict()
    action_files = sorted((path / "action").glob(f"{split}-*.parquet"))
    actions = pq.read_table(action_files, columns=["session_id", "action_id", "timestamp", "action_type", "click_type"]).to_pydict()
    session_ids = set(sessions["session_id"])
    if len(session_ids) != len(sessions["session_id"]) or not set(sessions["user_id"]) <= users:
        raise ValueError(f"{split} 用户与会话关联不一致")
    if len(set(actions["action_id"])) != len(actions["action_id"]):
        raise ValueError(f"{split} action_id 重复")
    if set(actions["session_id"]) != session_ids or len(actions["action_id"]) != sum(sessions["action_count"]):
        raise ValueError(f"{split} 动作与会话计数不一致")
    grouped = defaultdict(list)
    last_time = {}
    counts = Counter()
    for sid, timestamp, action_type, click_type in zip(
            actions["session_id"], actions["timestamp"], actions["action_type"], actions["click_type"], strict=True):
        if sid in last_time and timestamp < last_time[sid]:
            raise ValueError(f"{split} 会话内动作时间倒序：{sid}")
        last_time[sid] = timestamp
        label = event_label(action_type, click_type)
        grouped[sid].append(label)
        counts[label] += 1
    if any(len(grouped[sid]) != n for sid, n in zip(sessions["session_id"], sessions["action_count"], strict=True)):
        raise ValueError(f"{split} 单会话动作计数不一致")
    return dict(grouped), users, session_ids, counts


def compare(train: dict[str, list[str]], test: dict[str, list[str]]) -> dict:
    classes = sorted({label for seq in train.values() for label in seq})
    unseen = {label for seq in test.values() for label in seq} - set(classes)
    if unseen:
        raise ValueError(f"测试集有训练集未见的动作类别：{sorted(unseen)}")
    frequency = Counter(label for seq in train.values() for label in seq)
    transitions = defaultdict(Counter)
    for seq in train.values():
        previous = "<start>"
        for label in seq:
            transitions[previous][label] += 1
            previous = label
    alpha = 1
    global_total = sum(frequency.values()) + alpha * len(classes)
    global_probs = {label: (frequency[label] + alpha) / global_total for label in classes}
    global_best = max(classes, key=lambda label: global_probs[label])
    by_session = []
    label_counts = Counter()
    for sid, seq in test.items():
        previous = "<start>"
        global_loss = transition_loss = 0.0
        global_correct = transition_correct = 0
        for label in seq:
            row = transitions[previous]
            denominator = sum(row.values()) + alpha * len(classes)
            probability = (row[label] + alpha) / denominator
            transition_best = max(classes, key=lambda candidate: row[candidate] + alpha)
            global_loss -= math.log(global_probs[label])
            transition_loss -= math.log(probability)
            global_correct += global_best == label
            transition_correct += transition_best == label
            label_counts[label] += 1
            previous = label
        by_session.append((len(seq), global_loss, transition_loss, global_correct, transition_correct))
    array = np.asarray(by_session, dtype=float)
    totals = array.sum(axis=0)
    rng = np.random.default_rng(42)
    sample = rng.integers(0, len(array), (2000, len(array)))
    sampled = array[sample].sum(axis=1)
    gain = (sampled[:, 1] - sampled[:, 2]) / sampled[:, 0]
    return {
        "train_actions": sum(map(len, train.values())),
        "test_actions": int(totals[0]),
        "classes": classes,
        "test_label_counts": dict(sorted(label_counts.items())),
        "primary_metric": "next_action_log_loss",
        "historical_frequency": {"log_loss": float(totals[1] / totals[0]), "top1_accuracy": float(totals[3] / totals[0])},
        "first_order_transition": {"log_loss": float(totals[2] / totals[0]), "top1_accuracy": float(totals[4] / totals[0])},
        "transition_minus_frequency_log_loss_gain": float((totals[1] - totals[2]) / totals[0]),
        "gain_95pct_session_bootstrap_interval": np.quantile(gain, [0.025, 0.975]).tolist(),
        "bootstrap_repetitions": 2000,
        "smoothing": "add-one over the train action classes",
    }


def evaluate(root: Path) -> dict:
    source = {}
    for relative, expected in FILES.items():
        file = root / relative
        digest = hashlib.sha256()
        with file.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError(f"OPeRA 来源 SHA-256 不匹配：{relative}")
        source[relative] = {"sha256": expected, "bytes": file.stat().st_size}
    train, train_users, train_sessions, _ = sequences(root, "train")
    test, test_users, test_sessions, _ = sequences(root, "test")
    if train_sessions & test_sessions:
        raise ValueError("训练和测试会话重叠")
    scores = compare(train, test)
    return {
        "dataset_id": "opera-filtered",
        "benchmark": "BehaviorBench",
        "evaluation_status": "exploratory",
        "source_url": "https://huggingface.co/datasets/NEU-HAI/OPeRA",
        "source_revision": REVISION,
        "license": "CC BY 4.0",
        "files": source,
        "sha256": hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest(),
        "rows": scores["train_actions"] + scores["test_actions"],
        "split": {
            "method": "published train/test session split",
            "train_sessions": len(train_sessions), "test_sessions": len(test_sessions),
            "train_users": len(train_users), "test_users": len(test_users),
            "user_overlap": len(train_users & test_users), "unique_users": len(train_users | test_users),
        },
        "feature_availability": "previous action category only; no current page, product, persona, or target action",
        "target_definition": "next filtered action category; purchase denotes intent click including add-to-cart, not confirmed payment",
        "scope": "English Amazon shopping interaction logs; no Chinese home-appliance sales or marketing-lift claim",
        **scores,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="复算 OPeRA 下一步购物行为统计基线")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2] / "data/opera/OPeRA_filtered")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()

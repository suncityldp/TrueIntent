"""Human retest reference for the Twin-2K-500 persona benchmark."""

import hashlib
import json
from io import BytesIO
from zipfile import BadZipFile, ZipFile

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split


SOURCE = "https://huggingface.co/datasets/LLM-Digital-Twin/Twin-2K-500"
FILES = ("wave1_3_response.csv", "wave4_response.csv", "question_catalog.json")


def evaluate(data: bytes) -> dict:
    try:
        with ZipFile(BytesIO(data)) as archive:
            files = {name: archive.read(name) for name in FILES}
    except (BadZipFile, KeyError) as exc:
        raise ValueError("Twin 压缩包须包含 wave1_3_response.csv、wave4_response.csv 和 question_catalog.json") from exc
    earlier = pd.read_csv(BytesIO(files[FILES[0]]), dtype=str).set_index("pid")
    later = pd.read_csv(BytesIO(files[FILES[1]]), dtype=str).set_index("pid")
    catalog = json.loads(files[FILES[2]])
    if earlier.index.has_duplicates or later.index.has_duplicates or set(earlier.index) != set(later.index):
        raise ValueError("Twin 两轮回答的参与者 ID 必须唯一且一致")
    if not isinstance(catalog, list):
        raise ValueError("Twin 题目目录格式无效")
    question_type = {column: entry["QuestionType"] for entry in catalog for column in entry["csv_columns"]}
    columns = [column for column in later if column in earlier and question_type.get(column) in {"MC", "Matrix"}]
    if not columns:
        raise ValueError("Twin 文件缺少可重测的选择题")
    earlier = earlier.reindex(later.index)
    train_ids, test_ids = train_test_split(later.index.to_numpy(), test_size=0.25, random_state=42)
    train = later.loc[train_ids]
    test = later.loc[test_ids]
    previous = earlier.loc[test_ids]
    modal_correct = np.zeros(len(test), dtype=int)
    previous_correct = np.zeros(len(test), dtype=int)
    valid_count = np.zeros(len(test), dtype=int)
    question_scores = []
    for column in columns:
        valid = previous[column].notna() & test[column].notna() & (previous[column].str.strip() != "") & (test[column].str.strip() != "")
        if not valid.any():
            continue
        train_values = train[column].dropna()
        train_values = train_values[train_values.str.strip() != ""]
        if train_values.empty:
            continue
        mode = train_values.mode().iloc[0]
        observed = test.loc[valid, column]
        same = (previous.loc[valid, column] == observed).to_numpy()
        mode_match = (observed == mode).to_numpy()
        selected = valid.to_numpy()
        valid_count[selected] += 1
        previous_correct[selected] += same.astype(int)
        modal_correct[selected] += mode_match.astype(int)
        question_scores.append({"column": column, "test_answers": int(valid.sum()), "modal_accuracy": float(mode_match.mean()), "previous_answer_accuracy": float(same.mean())})
    included = valid_count > 0
    if not included.any():
        raise ValueError("Twin 留出用户没有可比较的重测答案")
    modal_person = modal_correct[included] / valid_count[included]
    previous_person = previous_correct[included] / valid_count[included]
    rng = np.random.default_rng(42)
    samples = rng.integers(0, len(previous_person), size=(1000, len(previous_person)))
    improvement = (previous_person - modal_person)[samples].mean(axis=1)
    return {
        "benchmark": "PersonaBench",
        "dataset": "Twin-2K-500 human wave 4 retest",
        "source": SOURCE,
        "sha256": hashlib.sha256(data).hexdigest(),
        "source_file_sha256": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
        "participants": len(later),
        "eligible_choice_columns": len(question_scores),
        "split": {"method": "participant-disjoint 25% holdout, seed 42", "train_participants": len(train_ids), "test_participants": len(test_ids), "test_participants_with_answers": int(included.sum())},
        "test_answer_cells": int(valid_count.sum()),
        "primary_metric": "mean per-participant exact-answer accuracy on repeated MC/Matrix questions",
        "baselines": {
            "training_population_question_mode": {"participant_macro_accuracy": float(modal_person.mean()), "question_macro_accuracy": float(np.mean([row["modal_accuracy"] for row in question_scores])), "answer_micro_accuracy": float(modal_correct.sum() / valid_count.sum())},
            "own_earlier_answer": {"participant_macro_accuracy": float(previous_person.mean()), "question_macro_accuracy": float(np.mean([row["previous_answer_accuracy"] for row in question_scores])), "answer_micro_accuracy": float(previous_correct.sum() / valid_count.sum())},
        },
        "own_answer_minus_mode_95pct_participant_bootstrap_interval": np.quantile(improvement, [0.025, 0.975]).tolist(),
        "question_scores": question_scores,
        "evaluation_status": "exploratory",
        "scope": "美国参与者问卷重测的选择题基线；早期本人回答可用，第四轮答案仅作标签；尚未评测 LLM 画像，也不代表中国电商购买预测",
    }

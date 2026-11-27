"""SSR zh-v0.1: official minimum-similarity subtraction with two Chinese anchor sets."""

import numpy as np


ANCHOR_SETS = [
    [
        "我明确不会购买这件商品。",
        "我大概率不会购买这件商品。",
        "我还没有决定是否购买这件商品。",
        "我大概率会购买这件商品。",
        "我明确想购买这件商品。",
    ],
    [
        "这件商品不适合我，我不会下单。",
        "这件商品吸引力不够，我倾向于不下单。",
        "我需要更多信息才能决定是否下单。",
        "这件商品基本符合需求，我倾向于下单。",
        "这件商品正是我需要的，我准备下单。",
    ],
]
ALGORITHM_VERSION = "official-min-subtract-zh-v0.1"


def score(response_vector: list[float], anchor_vectors: list[list[list[float]]], temperature: float = 1.0, epsilon: float = 1e-6) -> dict:
    response = np.asarray(response_vector, dtype=float)
    anchors = np.asarray(anchor_vectors, dtype=float)
    if anchors.ndim != 3 or anchors.shape[1] != 5 or response.ndim != 1 or anchors.shape[2] != response.size:
        raise ValueError("SSR 向量维度或五级锚点数量错误")
    if not np.isfinite(anchors).all() or not np.isfinite(response).all():
        raise ValueError("SSR 向量包含非有限数")
    norm = np.linalg.norm(response)
    anchor_norms = np.linalg.norm(anchors, axis=2)
    if norm == 0 or np.any(anchor_norms == 0):
        raise ValueError("SSR 向量不能为零")
    if temperature <= 0 or epsilon <= 0:
        raise ValueError("SSR 温度与平滑参数必须为正")

    similarities = (1 + np.einsum("d,skd->sk", response / norm, anchors / anchor_norms[..., None])) / 2
    numerators = similarities - similarities.min(axis=1, keepdims=True)
    numerators[:, np.argmin(similarities, axis=1)] += epsilon
    pmfs = numerators / numerators.sum(axis=1, keepdims=True)
    pmf = pmfs.mean(axis=0)
    if temperature != 1:
        pmf = pmf ** (1 / temperature)
        pmf /= pmf.sum()
    return {
        "intent_distribution": pmf.tolist(),
        "expected_intent_score": float(pmf @ np.arange(1, 6)),
        "top_box_probability": float(pmf[4]),
        "top_two_box_probability": float(pmf[3:].sum()),
        "anchor_set_version": "zh-v0.1",
        "ssr_algorithm_version": ALGORITHM_VERSION,
    }

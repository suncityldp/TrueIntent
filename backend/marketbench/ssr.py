"""SSR zh-v0.1/zh-v0.2: official minimum-similarity subtraction with Chinese anchor sets and embedding diagnostics."""

import numpy as np


ANCHOR_SETS_BY_VERSION = {
    "zh-v0.1": [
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
    ],
    # Exploratory candidate designed to reduce positive lexical overlap on hesitant/negated replies.
    # Requires Chinese embedding and real human survey validation before replacing zh-v0.1.
    "zh-v0.2": [
        [
            "我明确拒绝购买，完全不会下单。",
            "我有明显顾虑，大概率不会购买。",
            "我现在犹豫观望，尚未决定买不买。",
            "整体比较认可，大概率会下单购买。",
            "非常确定要买，现在就准备付款下单。",
        ],
        [
            "直接放弃，不可能买这件商品。",
            "目前不太想买，倾向于先不下单或去比价。",
            "需要核实更多价格、服务或规格信息后再决定。",
            "基本达到预期，倾向于入手这件商品。",
            "完全满足要求，决定立刻购买结算。",
        ],
        [
            "价格、规则或产品让我排斥，坚决不买。",
            "吸引力不足或存在疑问，暂时不打算购买。",
            "还在权衡利弊，买与不买都不确定。",
            "利大于弊，八成会选择买这一款。",
            "毫不犹豫，就选这款马上下单。",
        ],
        [
            "不会下单，已排除这个方案。",
            "暂不下单，更大可能会放弃或等待。",
            "持中立态度，还需要继续了解才能决定。",
            "有意向购买，很可能尽快下单。",
            "购买意愿很强，准备直接成交。",
        ],
    ],
}
ANCHOR_SETS = ANCHOR_SETS_BY_VERSION["zh-v0.1"]
ALGORITHM_VERSION = "official-min-subtract-zh-v0.1"
ALGORITHM_VERSION_BY_ANCHOR = {
    "zh-v0.1": "official-min-subtract-zh-v0.1",
    "zh-v0.2": "official-min-subtract-zh-v0.2",
}


def anchor_sets_for(version: str = "zh-v0.1") -> list[list[str]]:
    if version not in ANCHOR_SETS_BY_VERSION:
        raise ValueError(f"不支持的 SSR 中文锚点版本：{version}")
    return ANCHOR_SETS_BY_VERSION[version]


def _validate_anchors(anchor_vectors: list[list[list[float]]]) -> np.ndarray:
    anchors = np.asarray(anchor_vectors, dtype=float)
    if anchors.ndim != 3 or anchors.shape[1] != 5 or anchors.shape[0] < 1 or anchors.shape[2] < 1:
        raise ValueError("SSR 向量维度或五级锚点数量错误")
    if not np.isfinite(anchors).all():
        raise ValueError("SSR 向量包含非有限数")
    norms = np.linalg.norm(anchors, axis=2)
    if np.any(norms == 0):
        raise ValueError("SSR 向量不能为零")
    return anchors


def _per_set_pmfs(response: np.ndarray, anchors: np.ndarray, epsilon: float = 1e-6) -> tuple[np.ndarray, np.ndarray]:
    norm = np.linalg.norm(response)
    anchor_norms = np.linalg.norm(anchors, axis=2)
    if norm == 0 or np.any(anchor_norms == 0):
        raise ValueError("SSR 向量不能为零")
    similarities = (1 + np.einsum("d,skd->sk", response / norm, anchors / anchor_norms[..., None])) / 2
    numerators = similarities - similarities.min(axis=1, keepdims=True)
    numerators[:, np.argmin(similarities, axis=1)] += epsilon
    pmfs = numerators / numerators.sum(axis=1, keepdims=True)
    return similarities, pmfs


def score(
    response_vector: list[float],
    anchor_vectors: list[list[list[float]]],
    temperature: float = 1.0,
    epsilon: float = 1e-6,
    anchor_set_version: str = "zh-v0.1",
) -> dict:
    response = np.asarray(response_vector, dtype=float)
    anchors = _validate_anchors(anchor_vectors)
    if response.ndim != 1 or anchors.shape[2] != response.size:
        raise ValueError("SSR 向量维度或五级锚点数量错误")
    if not np.isfinite(response).all():
        raise ValueError("SSR 向量包含非有限数")
    if temperature <= 0 or epsilon <= 0:
        raise ValueError("SSR 温度与平滑参数必须为正")

    _, pmfs = _per_set_pmfs(response, anchors, epsilon=epsilon)
    pmf = pmfs.mean(axis=0)
    if temperature != 1:
        pmf = pmf ** (1 / temperature)
        pmf /= pmf.sum()
    return {
        "intent_distribution": pmf.tolist(),
        "expected_intent_score": float(pmf @ np.arange(1, 6)),
        "top_box_probability": float(pmf[4]),
        "top_two_box_probability": float(pmf[3:].sum()),
        "anchor_set_version": anchor_set_version,
        "ssr_algorithm_version": ALGORITHM_VERSION_BY_ANCHOR.get(anchor_set_version, ALGORITHM_VERSION),
    }


def diagnose_anchors(anchor_vectors: list[list[list[float]]]) -> dict:
    """Measure anchor separation and ordinal geometry in the embedding space."""
    anchors = _validate_anchors(anchor_vectors)
    unit = anchors / np.linalg.norm(anchors, axis=2, keepdims=True)
    polar_cosines = []
    min_cosines = []
    monotonic_checks = 0
    monotonic_passed = 0
    per_set = []
    for index, matrix in enumerate(unit):
        cos = matrix @ matrix.T
        polar = float(cos[0, 4])
        offdiag = cos[~np.eye(5, dtype=bool)]
        set_checks = 0
        set_passed = 0
        # For every anchor i and farther anchor k (|i-k| > |i-j| on the same side), cos(i,j) should exceed cos(i,k).
        for i in range(5):
            for step in range(1, 4):
                if i + step + 1 < 5:
                    set_checks += 1
                    set_passed += int(cos[i, i + step] > cos[i, i + step + 1])
                if i - step - 1 >= 0:
                    set_checks += 1
                    set_passed += int(cos[i, i - step] > cos[i, i - step - 1])
        monotonic_checks += set_checks
        monotonic_passed += set_passed
        polar_cosines.append(polar)
        min_cosines.append(float(offdiag.min()))
        per_set.append({
            "anchor_set_index": index,
            "polar_cosine_l1_l5": polar,
            "min_offdiag_cosine": float(offdiag.min()),
            "max_offdiag_cosine": float(offdiag.max()),
            "ordinal_monotonicity_rate": set_passed / set_checks if set_checks else 1.0,
        })
    monotonicity_rate = monotonic_passed / monotonic_checks if monotonic_checks else 1.0
    max_polar = max(polar_cosines)
    flags = []
    if max_polar >= 0.85:
        flags.append("collapsed_anchor_polarity")
    if monotonicity_rate < 0.75:
        flags.append("non_monotonic_anchor_geometry")
    return {
        "anchor_set_count": int(anchors.shape[0]),
        "embedding_dim": int(anchors.shape[2]),
        "mean_polar_cosine_l1_l5": float(np.mean(polar_cosines)),
        "max_polar_cosine_l1_l5": max_polar,
        "min_offdiag_cosine": min(min_cosines),
        "ordinal_monotonicity_rate": monotonicity_rate,
        "per_anchor_set": per_set,
        "health_flags": flags,
        "status": "degraded_embedding_separation" if flags else "healthy",
    }


def diagnose_ssr_run(
    response_vectors: list[list[float]],
    anchor_vectors: list[list[list[float]]],
    epsilon: float = 1e-6,
) -> dict:
    """Audit anchor geometry, response similarity spread, and cross-anchor disagreement."""
    report = diagnose_anchors(anchor_vectors)
    if not response_vectors:
        report.update(response_count=0, mean_similarity_spread=None, min_similarity_spread=None,
                      per_set_mean_scores=[], mean_anchor_set_disagreement=None)
        return report
    anchors = _validate_anchors(anchor_vectors)
    levels = np.arange(1, 6, dtype=float)
    spreads = []
    per_set_scores = []
    disagreements = []
    for vector in response_vectors:
        response = np.asarray(vector, dtype=float)
        if response.ndim != 1 or response.size != anchors.shape[2] or not np.isfinite(response).all():
            raise ValueError("SSR 诊断向量维度或数值无效")
        similarities, pmfs = _per_set_pmfs(response, anchors, epsilon=epsilon)
        spreads.append((similarities.max(axis=1) - similarities.min(axis=1)).tolist())
        scores = (pmfs @ levels).tolist()
        per_set_scores.append(scores)
        if len(scores) >= 2:
            diffs = [abs(scores[i] - scores[j]) for i in range(len(scores)) for j in range(i + 1, len(scores))]
            disagreements.append(float(np.mean(diffs)))
    spread_arr = np.asarray(spreads, dtype=float)
    score_arr = np.asarray(per_set_scores, dtype=float)
    mean_spread = float(spread_arr.mean())
    mean_disagreement = float(np.mean(disagreements)) if disagreements else 0.0
    flags = list(report["health_flags"])
    if mean_spread < 0.03:
        flags.append("narrow_similarity_spread")
    if len(anchors) >= 2 and mean_disagreement >= 0.40:
        flags.append("high_anchor_set_disagreement")
    report.update(
        response_count=len(response_vectors),
        mean_similarity_spread=mean_spread,
        min_similarity_spread=float(spread_arr.min()),
        per_set_mean_similarity_spread=spread_arr.mean(axis=0).tolist(),
        per_set_mean_scores=score_arr.mean(axis=0).tolist(),
        mean_anchor_set_disagreement=mean_disagreement,
        health_flags=flags,
        status="degraded_embedding_separation" if flags else "healthy",
    )
    return report

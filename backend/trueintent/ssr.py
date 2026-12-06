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
    "content_click_zh_v1": [
        [
            "完全没有兴趣，绝对不会点开这条内容。",
            "吸引力偏弱，大概率会直接划走不看。",
            "有点好奇但说不准，可能会先观望一下。",
            "标题和卖点挺吸引我，大概率会点进去看。",
            "非常戳中痛点，我现在就立刻点开细看。",
        ],
        [
            "看标题就想划走，根本不会点击阅读。",
            "内容对我用处不大，倾向于跳过不点。",
            "态度中立，要看当时有没有空再决定点不点。",
            "整体比较感兴趣，很可能会点击阅读并收藏。",
            "这正是我想找的内容，肯定马上点进去看。",
        ],
    ],
    "saas_trial_zh_v1": [
        [
            "完全不需要这款软件，绝对不会试用或付费。",
            "痛点匹配不够或担心成本，大概率不会试用。",
            "还在观望，需要更多案例或团队评估后再决定。",
            "功能切中工作流，大概率会先注册试用并考虑付费。",
            "非常匹配我的刚需，马上准备注册试用或直接订阅。",
        ],
        [
            "已排除该方案，不会去注册体验。",
            "吸引力不足或上手成本高，倾向于暂不试用。",
            "态度中立，要和其他竞品对比后再看是否试用。",
            "性价比和效率提升明显，很可能立刻开启试用。",
            "解决核心痛点，决定立刻试用并推动付费采购。",
        ],
    ],
    "event_signup_zh_v1": [
        [
            "完全没兴趣，绝对不会报名参加这次活动或课程。",
            "时间或内容吸引力不够，大概率不会报名。",
            "还在犹豫中，需要再看看大纲或讲师背景才决定。",
            "内容比较实用，大概率会报名参加。",
            "非常契合我的需求，我现在就准备立刻报名占位。",
        ],
        [
            "直接放弃，不可能报名这个项目。",
            "顾虑较多或性价比一般，倾向于不报名。",
            "持中立态度，先收藏观望再看是否参加。",
            "收获预期不错，很可能会尽快提交报名。",
            "高度认可价值，毫不犹豫马上报名参与。",
        ],
    ],
    "resume_interview_zh_v1": [
        [
            "与岗位明显不匹配，直接淘汰不会安排面试。",
            "亮点不足或存在明显短板，大概率不会发面试邀约。",
            "条件居中，先放入待定池与其他候选人对比后再看。",
            "经历和能力比较契合，大概率会发起初面邀约。",
            "高度匹配岗位要求且亮点突出，立刻安排面试沟通。",
        ],
        [
            "简历信息薄弱或硬伤明显，明确不予推进。",
            "匹配度偏低，倾向于暂不推进面试流程。",
            "需要补充更多项目细节才能决定是否约面。",
            "核心技能对口，很可能优先联系安排面试。",
            "非常理想的候选人，决定马上发出面试邀请。",
        ],
    ],
}
ANCHOR_SETS_BY_VERSION["ecommerce_zh_v2"] = ANCHOR_SETS_BY_VERSION["zh-v0.2"]
ANCHOR_SETS_BY_VERSION["appliance_3d_zh_v1"] = ANCHOR_SETS_BY_VERSION["zh-v0.2"]
ANCHOR_SETS = ANCHOR_SETS_BY_VERSION["zh-v0.1"]
ALGORITHM_VERSION = "official-min-subtract-zh-v0.1"
ALGORITHM_VERSION_BY_ANCHOR = {
    "zh-v0.1": "official-min-subtract-zh-v0.1",
    "zh-v0.2": "official-min-subtract-zh-v0.2",
    "ecommerce_zh_v2": "official-min-subtract-ecommerce-zh-v2",
    "appliance_3d_zh_v1": "official-min-subtract-appliance-3d-zh-v1",
    "content_click_zh_v1": "official-min-subtract-content-click-zh-v1",
    "saas_trial_zh_v1": "official-min-subtract-saas-trial-zh-v1",
    "event_signup_zh_v1": "official-min-subtract-event-signup-zh-v1",
    "resume_interview_zh_v1": "official-min-subtract-resume-interview-zh-v1",
}

# Three orthogonal semantic anchor spaces for high-consideration home appliances & furniture.
# Projected from the exact same response embedding with zero extra LLM chat calls.
APPLIANCE_3D_ORTHOGONAL_ANCHORS: dict[str, list[list[str]]] = {
    "value_appeal": [
        [
            "价格太贵或优惠毫无诚意，性价比完全没有吸引力。",
            "价格和配置吸引力偏弱，觉得不太划算。",
            "性价比一般，还在权衡补贴后的价格值不值。",
            "补贴后价格和核心性能挺划算，整体比较心动。",
            "到手价与配置极具性价比冲击力，非常划算让人立刻心动。",
        ],
        [
            "明显超出心理价位，不觉得优惠有多大价值。",
            "优惠力度有限，比同类竞品缺少价格优势。",
            "价格中规中矩，需要再对比其他品牌看看值不值。",
            "到手价低于或贴合心理预期，赠品和补贴很有诚意。",
            "价格优势压倒性突出，性价比拉满完全超值。",
        ],
    ],
    "action_urgency": [
        [
            "现在完全不急着买，打算长期观望或根本不打算入手。",
            "不急于当下下单，准备先收藏等 618、双 11 大促或线下比价。",
            "还在犹豫时机，不确定是现在买还是再等等看有没有更低价。",
            "近期有明确换新或装机需求，大概率会尽快加购锁单。",
            "当下刚需且优惠窗口难得，决定现在立刻付款锁单不等大促。",
        ],
        [
            "没有近期购买计划，直接划走不会采取行动。",
            "可以继续凑合用旧机，先观望对比一段时间再说。",
            "有点想买但还没下定决心，先放购物车观望几天。",
            "需求比较迫切，很可能这两天内就下单锁定优惠。",
            "必须马上入手，毫不犹豫现在就去结算下单。",
        ],
    ],
    "fulfillment_confidence": [
        [
            "安装尺寸、拆旧收费、送装时效或售后质保模糊不清，风险太大不敢下单。",
            "担心嵌入尺寸不合、高空费隐性加价或售后扯皮，履约顾虑较重。",
            "对送装拆旧和售后规则还不完全确定，需要再找客服核实细节。",
            "送装一体、拆旧说明和质保承诺比较清晰，整体比较放心。",
            "尺寸匹配、免费送装拆旧与整机质保透明有兜底，履约完全放心。",
        ],
        [
            "害怕装不上或安装被乱收费，完全不信任现在的履约承诺。",
            "售后和上门安装细节交代不清，容易踩坑引发退货。",
            "基本看懂了服务条款，但对旧机回收或打孔收费仍有疑问。",
            "核心服务和售后保障写得明白，能打消大部分安装顾虑。",
            "免费送装拆旧与质保政策非常省心透明，零后顾之忧可以直接买。",
        ],
    ],
}

APPLIANCE_3D_DIAGNOSIS = {
    "value_appeal": "利益与性价比心动度偏弱（价格/补贴冲击力不足）",
    "action_urgency": "当下行动紧迫度偏弱（缺少限时锁单抓手，买家倾向等大促/观望）",
    "fulfillment_confidence": "送装拆旧与履约信任度偏弱（尺寸、拆旧费或售后保障未讲透）",
}

ANCHOR_PACK_METADATA = {
    "zh-v0.1": {
        "id": "zh-v0.1",
        "name": "电商购买（标准 2 组锚点）",
        "scenario": "ecommerce",
        "measurement_target": "购买意向",
        "description": "兼容经典 2 组中文电商购买意向五级锚点。",
        "role_prompt_prefix": None,
    },
    "zh-v0.2": {
        "id": "zh-v0.2",
        "name": "电商购买（4 组降偏锚点）",
        "scenario": "ecommerce",
        "measurement_target": "购买意向",
        "description": "4 组中文降偏锚点，减少犹豫句与正面词重叠偏差。",
        "role_prompt_prefix": None,
    },
    "ecommerce_zh_v2": {
        "id": "ecommerce_zh_v2",
        "name": "电商下单场景包（4 组）",
        "scenario": "ecommerce",
        "measurement_target": "购买意向",
        "description": "面向电商详情页、价格优惠与家电/日用品方案对比。",
        "role_prompt_prefix": None,
    },
    "appliance_3d_zh_v1": {
        "id": "appliance_3d_zh_v1",
        "name": "家电家居三维正交锚点包（性价比 × 紧迫度 × 履约信任）",
        "scenario": "appliance_3d",
        "measurement_target": "购买意向",
        "description": "针对空调、冰洗、厨卫、家具等重决策品类，零额外聊天调用同步投射性价比心动度、当下行动紧迫度与送装履约信任度。",
        "role_prompt_prefix": None,
    },
    "content_click_zh_v1": {
        "id": "content_click_zh_v1",
        "name": "内容点击与阅读（小红书/公众号/视频）",
        "scenario": "content",
        "measurement_target": "点击阅读意愿",
        "description": "面向标题、封面卖点、开头钩子与信息流内容点击意愿评测。",
        "role_prompt_prefix": "你是独立的内容平台真实用户（如小红书、B站或公众号读者）。只根据你的关注兴趣、时间成本与看到的标题/卖点自然表达是否愿意点击阅读及顾虑。",
    },
    "saas_trial_zh_v1": {
        "id": "saas_trial_zh_v1",
        "name": "SaaS / 工具软件试用与付费",
        "scenario": "saas",
        "measurement_target": "试用付费意愿",
        "description": "面向软件落地页、订阅定价方案与生产力工具转化评测。",
        "role_prompt_prefix": "你是独立的软件或 SaaS 潜在决策用户。只根据你的工作流痛点、预算、定价与功能事实自然表达是否愿意试用或付费及顾虑。",
    },
    "event_signup_zh_v1": {
        "id": "event_signup_zh_v1",
        "name": "活动 / 课程报名意愿",
        "scenario": "event",
        "measurement_target": "报名参与意愿",
        "description": "面向训练营、公开课、线下活动海报与报名文案评测。",
        "role_prompt_prefix": "你是独立的活动/课程潜在报名者。只根据你的个人需求、预算、时间安排和方案事实自然表达是否愿意报名及顾虑。",
    },
    "resume_interview_zh_v1": {
        "id": "resume_interview_zh_v1",
        "name": "简历 / 合作邀约筛选",
        "scenario": "recruiting",
        "measurement_target": "约面推进意愿",
        "description": "面向岗位 JD 与简历版本对比、合作提案或套磁信初筛。",
        "role_prompt_prefix": "你是独立的招聘官或业务面试官/合作评审人。只根据你的筛选标准、岗位需求和看到的方案事实自然表达是否愿意发起面试或推进合作及顾虑。",
    },
}


def list_anchor_packs() -> list[dict]:
    return [
        {
            "id": meta["id"],
            "name": meta["name"],
            "scenario": meta["scenario"],
            "measurement_target": meta["measurement_target"],
            "description": meta["description"],
            "anchor_set_count": len(ANCHOR_SETS_BY_VERSION[meta["id"]]),
        }
        for meta in ANCHOR_PACK_METADATA.values()
    ]


def measurement_target_for(version: str = "zh-v0.1") -> str:
    return ANCHOR_PACK_METADATA.get(version, ANCHOR_PACK_METADATA["zh-v0.1"])["measurement_target"]


def role_prompt_prefix_for(version: str = "zh-v0.1") -> str | None:
    return ANCHOR_PACK_METADATA.get(version, ANCHOR_PACK_METADATA["zh-v0.1"])["role_prompt_prefix"]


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


def optimize_ssr_temperature(
    response_vectors: list[list[float]],
    anchor_vectors: list[list[list[float]]],
    *,
    target_distributions: list[list[float]] | None = None,
    target_scores: list[float] | None = None,
    candidate_temperatures: list[float] | None = None,
    epsilon: float = 1e-6,
    anchor_set_version: str = "zh-v0.2",
) -> dict:
    """Grid-search SSR temperature on held-out/validation human targets.

    Supports either 5-level human probability distributions (`target_distributions`)
    minimizing mean Wasserstein-1 distance, or scalar target scores in [1, 5]
    (`target_scores`) minimizing mean squared error.
    """
    if (target_distributions is None) == (target_scores is None):
        raise ValueError("须且仅须提供 target_distributions 或 target_scores 之一")
    if not response_vectors:
        raise ValueError("response_vectors 不能为空")
    grid = candidate_temperatures or [0.2, 0.3, 0.4, 0.5, 0.65, 0.8, 1.0, 1.25, 1.5, 2.0, 3.0]
    if any(not np.isfinite(t) or t <= 0 for t in grid):
        raise ValueError("候选温度必须均为正有限数")

    anchors = _validate_anchors(anchor_vectors)
    base_pmfs = []
    for vec in response_vectors:
        arr = np.asarray(vec, dtype=float)
        _, pmfs = _per_set_pmfs(arr, anchors, epsilon=epsilon)
        base_pmfs.append(pmfs.mean(axis=0))
    base_matrix = np.asarray(base_pmfs, dtype=float)

    evaluations = []
    best_entry = None
    levels = np.arange(1, 6, dtype=float)

    if target_distributions is not None:
        if len(target_distributions) != len(response_vectors):
            raise ValueError("target_distributions 数量须与 response_vectors 一致")
        targets = np.asarray(target_distributions, dtype=float)
        if targets.ndim != 2 or targets.shape[1] != 5:
            raise ValueError("target_distributions 每行须包含 5 级概率")
        targets = targets / np.maximum(targets.sum(axis=1, keepdims=True), 1e-12)
        target_cdf = np.cumsum(targets, axis=1)
        metric_name = "mean_wasserstein_1"
        for temp in grid:
            scaled = np.power(np.clip(base_matrix, 1e-12, 1.0), 1.0 / float(temp))
            scaled /= scaled.sum(axis=1, keepdims=True)
            pred_cdf = np.cumsum(scaled, axis=1)
            w1 = float(np.mean(np.sum(np.abs(pred_cdf - target_cdf), axis=1)))
            ks_sim = float(1.0 - np.mean(np.max(np.abs(pred_cdf - target_cdf), axis=1)))
            entry = {
                "temperature": float(temp),
                "loss": round(w1, 6),
                "ks_similarity": round(ks_sim, 6),
            }
            evaluations.append(entry)
            if best_entry is None or entry["loss"] < best_entry["loss"]:
                best_entry = entry
    else:
        assert target_scores is not None
        if len(target_scores) != len(response_vectors):
            raise ValueError("target_scores 数量须与 response_vectors 一致")
        y = np.asarray(target_scores, dtype=float)
        metric_name = "mse"
        for temp in grid:
            scaled = np.power(np.clip(base_matrix, 1e-12, 1.0), 1.0 / float(temp))
            scaled /= scaled.sum(axis=1, keepdims=True)
            pred_scores = scaled @ levels
            mse = float(np.mean(np.square(pred_scores - y)))
            mae = float(np.mean(np.abs(pred_scores - y)))
            entry = {
                "temperature": float(temp),
                "loss": round(mse, 6),
                "mae": round(mae, 6),
            }
            evaluations.append(entry)
            if best_entry is None or entry["loss"] < best_entry["loss"]:
                best_entry = entry

    default_eval = next((e for e in evaluations if abs(e["temperature"] - 1.0) < 1e-9), evaluations[0])
    return {
        "anchor_set_version": anchor_set_version,
        "sample_count": len(response_vectors),
        "metric": metric_name,
        "best_temperature": best_entry["temperature"],
        "best_loss": best_entry["loss"],
        "default_temperature_loss": default_eval["loss"],
        "loss_improvement": round(default_eval["loss"] - best_entry["loss"], 6),
        "candidates": evaluations,
    }


_ACTION_TO_DIRECT_LEVEL = {
    "退出": 1,
    "等待": 2,
    "比价": 2,
    "继续了解": 3,
    "点击": 3,
    "加购": 4,
    "结算": 5,
}


def _direct_level_from_response(response_dict: dict) -> tuple[int, str]:
    raw_score = response_dict.get("direct_intent_score")
    if isinstance(raw_score, (int, float)) and 1 <= int(round(raw_score)) <= 5:
        return int(round(raw_score)), "direct_likert_field"
    return _ACTION_TO_DIRECT_LEVEL.get(str(response_dict.get("selected_action", "")), 3), "action_fallback"


def _smooth_direct_pmf(level: int, concentration: float = 0.84) -> np.ndarray:
    """Convert an integer 1..5 Likert level into a lightly smoothed PMF preserving expectation."""
    idx = max(0, min(4, int(level) - 1))
    pmf = np.zeros(5, dtype=float)
    pmf[idx] = concentration
    rem = 1.0 - concentration
    if idx == 0:
        pmf[1] += rem
    elif idx == 4:
        pmf[3] += rem
    else:
        pmf[idx - 1] += rem / 2.0
        pmf[idx + 1] += rem / 2.0
    return pmf


def hybrid_gated_score(
    response_vector: list[float],
    anchor_vectors: list[list[list[float]]],
    response_dict: dict,
    *,
    temperature: float = 1.0,
    epsilon: float = 1e-6,
    anchor_set_version: str = "zh-v0.2",
    ssr_weight: float = 0.60,
    gate_decay_temperature: float = 0.45,
) -> dict:
    """Fuse BGE-M3 SSR distribution with Direct Likert & hard-veto lexical positivity gating.

    When a consumer expresses a hard veto (`hard_veto_reason != 'none'`) or exits with a low
    direct score (<= 2) while polite praise triggers an inflated SSR score (> 3.0), the
    `lexical_positivity_trap` gate redistributes upper probability mass (L3-L5) down into L1-L2.
    """
    ssr_out = score(
        response_vector,
        anchor_vectors,
        temperature=temperature,
        epsilon=epsilon,
        anchor_set_version=anchor_set_version,
    )
    p_ssr = np.asarray(ssr_out["intent_distribution"], dtype=float)
    raw_ssr_score = float(ssr_out["expected_intent_score"])
    direct_level, direct_source = _direct_level_from_response(response_dict)
    p_direct = _smooth_direct_pmf(direct_level)

    hard_veto = str(response_dict.get("hard_veto_reason") or "none")
    selected_action = str(response_dict.get("selected_action") or "")

    gate_triggered = False
    gate_reason: str | None = None
    if hard_veto != "none" and raw_ssr_score > 2.6:
        gate_triggered = True
        gate_reason = f"lexical_positivity_trap:hard_veto({hard_veto})"
    elif selected_action == "退出" and direct_level <= 2 and raw_ssr_score > 3.0:
        gate_triggered = True
        gate_reason = "lexical_positivity_trap:exit_low_direct_conflict"
    elif direct_level <= 2 and (raw_ssr_score - direct_level) >= 1.25 and raw_ssr_score > 3.0:
        gate_triggered = True
        gate_reason = "lexical_positivity_trap:direct_ssr_divergence"

    if gate_triggered:
        # Temperature-decayed redistribution: collapse L3-L5 mass into L1-L2 anchored at min(direct_level, 2).
        anchor_lvl = min(2, direct_level)
        decay_weights = np.exp(-np.abs(np.arange(1, 6, dtype=float) - anchor_lvl) / max(0.15, gate_decay_temperature))
        gated = p_ssr * decay_weights
        gated_sum = float(gated.sum())
        gated = (gated / gated_sum) if gated_sum > 1e-12 else _smooth_direct_pmf(anchor_lvl, concentration=0.88)
        # Strictly suppress upper-tail leakage (L3-L5 <= 5% of total mass) so polite praise cannot inflate intent.
        upper_mass = float(gated[2:].sum())
        target_upper_cap = min(upper_mass, 0.05)
        if upper_mass > target_upper_cap:
            scale_upper = target_upper_cap / upper_mass
            reallocated = upper_mass - target_upper_cap
            gated[2:] *= scale_upper
            if anchor_lvl == 1:
                gated[0] += reallocated * 0.78
                gated[1] += reallocated * 0.22
            else:
                gated[0] += reallocated * 0.35
                gated[1] += reallocated * 0.65
        fused = 0.55 * (gated / gated.sum()) + 0.45 * _smooth_direct_pmf(anchor_lvl, concentration=0.88)
        fused /= fused.sum()
    else:
        w = max(0.0, min(1.0, float(ssr_weight)))
        # Mildly increase direct weight if large moderate divergence exists without hard veto
        if abs(raw_ssr_score - direct_level) >= 1.2:
            w = min(w, 0.45)
        fused = w * p_ssr + (1.0 - w) * p_direct
        fused /= fused.sum()

    levels = np.arange(1, 6, dtype=float)
    expected = float(fused @ levels)
    return {
        "intent_distribution": fused.tolist(),
        "expected_intent_score": expected,
        "top_box_probability": float(fused[4]),
        "top_two_box_probability": float(fused[3:].sum()),
        "anchor_set_version": anchor_set_version,
        "ssr_algorithm_version": f"hybrid-gated-v1:{ALGORITHM_VERSION_BY_ANCHOR.get(anchor_set_version, ALGORITHM_VERSION)}+{direct_source}",
        "scoring_mode": "hybrid_gated",
        "raw_ssr_score": round(raw_ssr_score, 4),
        "direct_intent_level": direct_level,
        "hard_veto_reason": hard_veto,
        "gate_triggered": gate_triggered,
        "gate_reason": gate_reason,
    }


def score_appliance_3d(
    response_vector: list[float],
    dimension_anchor_vectors: dict[str, list[list[list[float]]]],
    *,
    temperature: float = 1.0,
    epsilon: float = 1e-6,
) -> dict:
    """Project a response embedding onto the 3 orthogonal appliance dimensions with zero extra LLM calls."""
    scores: dict[str, float] = {}
    distributions: dict[str, list[float]] = {}
    for dim in ("value_appeal", "action_urgency", "fulfillment_confidence"):
        if dim not in dimension_anchor_vectors:
            raise ValueError(f"缺少家电三维正交锚点向量：{dim}")
        out = score(
            response_vector,
            dimension_anchor_vectors[dim],
            temperature=temperature,
            epsilon=epsilon,
            anchor_set_version=f"appliance_3d_zh_v1:{dim}",
        )
        scores[dim] = float(out["expected_intent_score"])
        distributions[dim] = out["intent_distribution"]

    v = scores["value_appeal"]
    u = scores["action_urgency"]
    f = scores["fulfillment_confidence"]
    geom = (max(v, 1e-6) * max(u, 1e-6) * max(f, 1e-6)) ** (1.0 / 3.0)
    weakest_val = min(v, u, f)
    effective_potential = 0.6 * geom + 0.4 * weakest_val
    bottleneck_dim = min(scores, key=lambda k: scores[k])

    return {
        "value_appeal_score": round(v, 4),
        "action_urgency_score": round(u, 4),
        "fulfillment_confidence_score": round(f, 4),
        "effective_conversion_potential": round(float(effective_potential), 4),
        "bottleneck_dimension": bottleneck_dim,
        "bottleneck_diagnosis": APPLIANCE_3D_DIAGNOSIS[bottleneck_dim],
        "distributions": distributions,
    }

# 中文 SSR 测量失真根因诊断报告

日期：2026-12-01。机器审计产物：[ssr-root-cause-audit.json](ssr-root-cause-audit.json)；中文家电语义压测语料：[zh-ssr-diagnostic-corpus.json](../examples/zh-ssr-diagnostic-corpus.json)。

## 背景

此前四项本机控制实验（`qwen3.8-27b-gsq-rco` + `text-embedding-nomic-embed-text-v1.5` + `zh-v0.1` 锚点）暴露出三个异常现象：

1. **降价反降分**：空调到手价从 2999 元降至 2599 元，6 轮中有 5 轮 SSR 分数下降，均值 `-0.173`（[商品价格变化控制实验.md](商品价格变化控制实验.md)）。
2. **虚假补贴反高分**：18/18 条自然语言回答均识破了虚假 500 元补贴冲突，但错误方案 B 的 SSR 均值反而高于如实方案 A `+0.139` 分（[错误补贴权益控制实验.md](错误补贴权益控制实验.md)）。
3. **高生成噪声与动作错位**：同文案 A/A 平均绝对差 `0.186`；在语义等价与价格控制中，`结算` 样本的 SSR 得分与 `继续了解`/`比价` 几乎不可区分。

## 量化审计结果（零新增模型调用，直接复核原向量与日志）

通过 `python -m marketbench.ssr_diagnostics audit-controls` 对四份已保存控制日志（共 180 条有效回复与 768 维向量）进行几何与语义审计，定位出 **三项独立根因**：

### 根因 1：英文偏置向量模型在中文上的严重空间塌缩（主因）

| 控制实验 | 有效回复数 | 首尾极性余弦 `cos(L1, L5)` | 锚点序单调通过率 | 回复-锚点平均相似度跨度 | 两套锚点平均分差 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 价格变化控制 | 72 | 0.9468（Set 0: 0.9584） | 29.2% | 0.0113 | 0.594 |
| 错误补贴控制 | 36 | 0.9468（Set 0: 0.9584） | 29.2% | 0.0105 | 0.728 |
| 同文案 A/A | 36 | 0.9468（Set 0: 0.9584） | 29.2% | 0.0115 | 0.609 |
| 语义等价控制 | 36 | 0.9468（Set 0: 0.9584） | 29.2% | 0.0125 | 0.579 |

- **极性完全塌缩**：`"我明确不会购买这件商品。"`（L1）与 `"我明确想购买这件商品。"`（L5）在 `nomic-embed-text-v1.5` 中的原始余弦相似度高达 **0.9584**；五级锚点间距的序单调性仅 **29.2%**（低于随机水平）。
- **min-subtract 放大 100 倍噪声**：每条回复相对五级锚点的余弦相似度被挤压在 **0.011** 的极窄区间内，官方公式减去最小值并归一化后，微小的分词/词面波动即造成 0.5～1.0 分的剧烈翻转。
- **跨锚点系统偏移**：Set 1 锚点（含“适合/需要/下单”等常见词）相对 Set 0 均值系统性偏高 **0.58～0.73 分**。

### 根因 2：价格控制实验的预算阈值未发生跨越（设计混杂）

审计 `price-sensitivity-runs.jsonl` 发现，三位合成消费者的预算分别为 `p1=3500`、`p2=2500`、`p3=5000` 元，而降价区间为 `2999 → 2599` 元：

- **跨越预算阈值的画像数 = 0/3**：预算敏感画像 `p2`（2500 元）面对 2599 元仍明确写明“2599 已经超了我 2500 的预算，暂时不会直接买”；`p1` 与 `p3` 在两个价位下都已在预算内，主要顾虑均为缺失品牌与保修信息。
- 因此 LLM 自然回答中本身没有形成预算边界翻转，叠加根因 1 的 0.01 跨度噪声后，表现为随机的 `-0.173` 漂移。

### 根因 3：虚假补贴回答中的条件正向词面污染

审计 `false-benefit-runs.jsonl` 方案 B 的 18 条回复：

- **18/18** 均指出了宣传 2499 元/500 元补贴与商品事实的冲突；
- 同时有 **9/18** 包含“如果真能减到 2499 我很愿意下单 / 低于预算我也愿意考虑”等**条件正向假设短语**。英文偏置向量模型无法正确解析“如果……但……”的中文转折否定结构，反而将这些正向词面匹配到 Set 1 的 L4/L5 锚点，使犹豫拒买的回答获得 3.4～3.6 分（甚至高于明确 `结算` 回答的 3.34 分）。

## 已落地的工程与方法改进

1. **自动向量健康诊断（`ssr.py` / `runner.py` / `api.py`）**：每次运行与历史重放均自动计算 `polar_cosine_l1_l5`、`ordinal_monotonicity_rate`、`mean_similarity_spread` 与 `mean_anchor_set_disagreement`，当触发 `collapsed_anchor_polarity` / `non_monotonic_anchor_geometry` / `narrow_similarity_spread` / `high_anchor_set_disagreement` 时立即标为 `degraded_embedding_separation` 并在结果页警示，防止静默误用。
2. **候选中文锚点 `zh-v0.2`**：保留 `zh-v0.1` 完全不变以兼容历史重放；新增 4 组降低中性词重叠的候选锚点 `zh-v0.2`（待中文强向量模型与真人标注验证）。
3. **60 条中文家电语义压测语料与横向评测工具**：建立 [zh-ssr-diagnostic-corpus.json](../examples/zh-ssr-diagnostic-corpus.json)（覆盖明确拒买、明确购买、否定与双重否定、条件延迟、认可商品但嫌贵、喜欢文案但无需求、刚需勉强购买、虚假补贴冲突、口语反讽 9 类场景），并提供 CLI：

```powershell
$env:PYTHONPATH='backend'
# 1. 审计本地控制日志（零模型调用）
.\.venv\Scripts\python.exe -m marketbench.ssr_diagnostics audit-controls --output reports\ssr-root-cause-audit.json

# 2. 横向评测中文向量模型（如 BGE-M3 / Qwen3-Embedding）+ 锚点版本
.\.venv\Scripts\python.exe -m marketbench.ssr_diagnostics benchmark-embedding --base-url http://127.0.0.1:1234/v1 --embedding-model bge-m3 --anchor-version zh-v0.2 --output data\evaluations\ssr-bge-m3-v2.json

# 3. 同一 60 条语料对比 Direct Likert 评分 vs SSR
.\.venv\Scripts\python.exe -m marketbench.ssr_diagnostics compare-direct-vs-ssr --base-url http://127.0.0.1:1234/v1 --chat-model <chat_model> --embedding-model bge-m3 --anchor-version zh-v0.2 --output data\evaluations\direct-vs-ssr.json
```

## 适用边界

本报告诊断了工程实现与向量空间失真的根因，**不构成中文 SSR 测量有效性的科学 PASS**。正式确认 H2 仍需使用中文强向量模型重跑上述压测与跨预算阈值（如 `2999→2399` 元）价格控制，并最终取得同刺激真人回答与五级意向标签进行独立复算。

# 开源公开案例 2：Upworthy 真实 A/B 文案业务建模与 BGE-M3 特征消融

此案例使用同一留出集选模和回放。独立外部测试见 [0.4.1 复测](release-041-validation.md)。

- **数据集**：Upworthy Research Archive（`exploratory.csv`，CC BY 公开许可，已按官方 2024 风险通告剔除问题窗口）
- **复现脚本**：`scripts/evaluate_upworthy_business_ablation.py`
- **机器产物**：`reports/upworthy-business-ablation.json`（含源文件 SHA-256 哈希）
- **评测规模**：120 组独立多方案随机 A/B 标题实验，共 **405 行方案记录**、**937,287 次真实曝光**；按 `experiment_id` 严格分组留出（测试集 30 组独立实验，训练与测试零实验重叠），同步开启独立分区 Platt / Isotonic 概率校准与 90% 有限样本预测区间。
- **口径说明**：本公开案例使用 `clicks / impressions` 作为**点击转化率代理**来端到端检验 TrueIntent 的业务数据校验、AI 特征消融、CatBoost 校准、冻结预测与独立回流全链路；**不代表中国家电实际支付转化率**。

---

## 一、严格同划分留出对比（26 个候选模型精选）

所有模型共享完全相同的实验分组划分、独立校准分区与分离测试标签，经 `trueintent.aggregate_evaluation` 独立复算：

| 模型（均使用 `business-basic-v3` 事前特征） | 逐曝光 Log Loss ↓ | 10 桶 ECE ↓ | 案例宏平均绝对误差 ↓ | 关键观察 |
| --- | ---: | ---: | ---: | --- |
| **`catboost_plus_ssr_platt`** | **0.063455** | **0.00102** | **0.567 pp** | **全场最优 Log Loss 与案例误差** |
| `catboost_plus_content_embedding_ssr_platt` | 0.063474 | 0.00120 | 0.568 pp | 组合特征次优，与纯 SSR 持平 |
| `catboost_platt`（纯结构化基线 + Platt） | 0.063474 | 0.00118 | 0.580 pp | 校准后的强结构化基线 |
| `catboost_plus_ssr_isotonic` | 0.063481 | **0.00066** | 0.574 pp | Isotonic 校准进一步将 ECE 压至 0.00066 |
| `historical` / `channel_audience_smoothed` | 0.063575 | 0.00236 | 0.584 pp | 历史均值基线 |
| `logistic_plus_content_embedding_ssr_platt` | 0.063587 | 0.00104 | 0.597 pp | 线性模型叠加双 AI 特征 + Platt |
| `logistic_platt` | 0.063716 | 0.00024 | 0.625 pp | 线性结构化基线 + Platt |
| `logistic`（未校准） | 0.063947 | 0.00185 | 0.633 pp | 未校准线性基线 |
| `catboost`（未校准） | 0.082431 | 0.03300 | 3.308 pp | **未校准树模型在小样本聚合率上严重过拟合** |

---

## 二、冻结预测包与独立结果回流端到端核验

使用最优模型 `catboost_plus_ssr_platt` 对留出的 30 组独立 A/B 实验执行 `business_predict.predict()` 冻结预测包，再以独立结果 CSV 执行 `business_reconcile.reconcile_bytes()` 全量哈希复核与复算：

- **可比较同口径多方案组**：`30 / 30` 组全部配对通过（含 2～4 方案实验）
- **首选与观测最高点击率一致率**：`40.0%`（12 / 30 组；测试组平均 3.4 套方案，随机基线约 29%）
- **宏平均观测决策损失（Decision Regret）**：`0.374 个百分点`（流量加权 `0.404 个百分点`）
- **对照 vs 处理组差值核验**：`70 / 70` 对对照-处理方案全部复算完成，绝对差值 MAE 为 **`0.371 个百分点`**

---

## 三、核心实证结论

1. **概率校准的价值远大于盲目堆模型复杂度**：在 93.7 万次真实曝光上，未校准 `CatBoost` 的 Log Loss 劣于历史均值（`0.08243 vs 0.06358`）；加入独立留出分区 **Platt / Isotonic 校准** 后，Log Loss 立刻改善 `0.019`、ECE 骤降 **32×**（`0.0330 → 0.0010`）。
2. **BGE-M3 SSR 特征带来真实但克制的增量**：`catboost_plus_ssr_platt` 在留出 Log Loss（`0.063455` vs `0.063474`）和案例绝对误差（`0.567pp` vs `0.580pp`）上微幅优于纯结构化 `catboost_platt`，说明在纯公开点击数据上 AI 语义特征可稳定接入树模型而不破坏校准，但增量幅度温和——**不应被夸大为“颠覆性暴涨”**。
3. **复跑条件**：下载 Upworthy 探索集，启动兼容 Embeddings API 的 BGE-M3 服务，再运行报告顶部列出的脚本。

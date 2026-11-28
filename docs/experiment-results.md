# MarketBench 实验结果索引

此处只记录实际完成的研究与适用范围。原始调用、数据哈希、统计单位和完整指标以链接报告为准；当前没有中国家电目标业务的独立成交标签或前瞻性随机实验。

| 任务 | 已完成的对照 | 当前判断与证据 |
| --- | --- | --- |
| UCI 购物会话 | 历史频率、Logistic、训练集内 Platt、CatBoost；冻结预测与标签独立复算 | 公开会话 `Revenue` 预测基线；CatBoost 相对 Logistic 的留出 Log Loss 差异区间跨零。独立复算与原 Logistic 报告四项指标完全一致。见 [UCI CatBoost 对照](../reports/UCI-CatBoost-对照.md)、[独立复算](../reports/独立转化评测复算.md)和 [模型产物](../reports/uci-model-artifact.json) |
| Upworthy 标题点击 | 同图配对的简单文案、TF-IDF、Nomic、无画像与合成画像 LLM；冻结选择与原始计数独立复算 | 439 组 LLM 独立留出中，三人合成画像没有显示相对等预算无画像的决策损失增益。另有 447 组 TF-IDF 基线留出，其独立复算主要指标与原报告完全一致。见 [LLM 独立留出](../reports/CreativeBench-Upworthy-LLM独立留出.md)及 [排序复算](../reports/独立营销排序评测复算.md) |
| Hillstrom 随机邮件 | 不发邮件、固定策略、个性化 T-Learner | 邮件实验的策略价值探索；个性化相对固定方案的区间跨零。见 [UpliftBench 报告](../reports/Hillstrom-首轮评测.md) |
| 淘宝调查 | 真人自报意向与问卷对点击的关联 | `Purchased` 合并加购且正例极少，未建立支付预测模型。见 [IntentBench 报告](../reports/IntentBench-首轮评测.md) |
| Twin 商品购买问卷 | 真人重测、题目众数、无画像与早期其他购买题画像 LLM；已生成画像预测按题目交换参与者 | 画像相对无画像的参与者配对准确率区间跨零；原匹配准确率 43.06%，置乱均值 47.14%，未见个体匹配优势。均为问卷自报，不是交易。见 [Twin LLM 对照](../reports/PersonaBench-Twin-LLM对照.md)和[置乱负对照](../reports/Twin-画像预测置乱负对照.md) |
| 消费者模拟稳定性 | 六轮 A/A 与语义等价候选 | 记录模型生成波动；不能验证真人感知等价或成交预测。见 [控制实验报告](../reports/消费者模拟稳定性控制实验.md) |
| 商品价格变化 | 同文案、同画像、商品事实到手价 2999→2599 元，六轮各两次文案重复 | 五轮 SSR 意向分数下降，六轮均值 -0.173 分；当前配置未呈现预期的降价方向响应。见[价格控制报告](../reports/商品价格变化控制实验.md) |
| SSR 数值 | 官方固定向量对照 | 算法数值一致；中文锚点的人类测量有效性仍待标签。见 [数值检查](../reports/ssr-official-check.json) |
| UCI 训练标签置乱 | 20 个固定种子只打乱训练标签，留出标签与模型结构不变 | 置乱模型 Log Loss 范围 0.42938～0.43615，高于保存模型的 0.39913；探索性明显泄漏检查，见 [控制报告](../reports/UCI-标签置乱控制.md) |

CreativeRanking 原始图片与列表尚未取得，见 [数据可得性核查](../reports/CreativeRanking-数据可得性核查.md)。工程验收和数据交接状态见 [进度](progress.md) 与 [交付清单](../reports/交付验收与数据交接.md)。

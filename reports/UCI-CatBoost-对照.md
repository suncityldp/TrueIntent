# UCI 购物会话基线：CatBoost 对照

UCI 官方 12,330 次购物会话按 Revenue 分层随机划分，训练 9,247 条，留出 3,083 条，种子 42。四种方法使用相同的留出集；Logistic 与 CatBoost 都只使用 `Month`、`OperatingSystems`、`Browser`、`Region`、`TrafficType`、`VisitorType`、`Weekend`、`SpecialDay` 八个会话入口背景字段。训练未使用可能包含后续行为信息的页面计数、停留时间及 `PageValues`。

| 方法 | Log Loss ↓ | Brier ↓ | ROC AUC ↑ | 10 桶 ECE ↓ |
| --- | ---: | ---: | ---: | ---: |
| 训练集历史购买率 | 0.43081 | 0.13078 | 0.50000 | 0.00003 |
| Logistic Regression | 0.39913 | 0.12219 | 0.69900 | 0.00890 |
| Logistic + 训练集内五折 Platt | 0.39920 | 0.12222 | 0.69982 | 0.00976 |
| CatBoost | 0.39866 | 0.12200 | 0.70109 | 0.01301 |

CatBoost 固定 500 轮、深度 5、学习率 0.03、种子 42，未根据测试集调参。相比 Logistic，留出集平均 Log Loss 改善 0.00047；以会话为单位做 2,000 次配对 bootstrap，95% 区间为 **[-0.00270, 0.00350]**。区间跨过零，当前不能判定 CatBoost 的预测损失更低；它的 10 桶 ECE 也更高。完整参数、数据 SHA-256 和精确指标见 [机器可读报告](uci-baseline.json)。

这些指标只对应公开购物会话的购买标签，不构成中国家电营销素材 CTR、支付 CVR 或营销增量的验证。

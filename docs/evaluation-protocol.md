# MarketBench 评测规则

依据完整版任务书 5.1～5.12。正式实验先按 [预注册配置示例](../examples/preregistration-example.json)确定研究假设、数据与划分版本、预测时点、单一主指标、最小有效改善、统计单位、预算、分群及校准准入，并用 `marketbench.preregistration` 写一次冻结。缺少业务阈值或独立标签的实验保持探索性或 `BLOCKED`。

训练、开发、校准和独立测试按原始实验、商品、消费者或时间等适合的单位隔离；同一营销实验各变体必须同分区。正式比较以事前冻结的预测和未参与调参的真实标签为输入，指标复算与模型生成分离。改变 Prompt、锚点、特征或超参数后，原测试集转为开发依据，下次正式验收须用新的未见数据。

业务事前预测可附加已冻结的预注册原文件，预测包将其摘要与实验 ID 写入清单，结果回流时再次复核；旧预测不要求附加。该关联只核对本地文件与预测输入一致，不替代外部实验登记或上线时间证明。

正式研究状态分为 `PASS`、`FAIL`、`INCONCLUSIVE`、`BLOCKED`。任务书默认以改善值的配对 95% 区间 `[L,U]` 和事前业务阈值 `δ` 判定：`L > δ` 才满足主指标 PASS，`U ≤ δ` 对应 FAIL，其余为 INCONCLUSIVE；分群、校准和成本约束还须同时满足。样本、标签、模型接口或原始实验条件缺失时才用 BLOCKED。工程运行成功、研究假设成立和商业适用范围分别记录。

当前已运行的控制：A/A、语义等价候选、Upworthy 与 Twin 的等调用预算对照、UCI 会话基线的训练标签置乱、Twin 已生成画像预测的参与者匹配置乱、Twin 提示层重新输入他人画像、同文案商品事实价格变化，以及显式错误补贴声称。价格控制六轮中五轮降价后的 SSR 分数下降，见[价格实验](../reports/商品价格变化控制实验.md)；错误补贴的自然回答识别了事实冲突，但错误文案的 SSR 分数六轮均值仍高 0.139 分，见[权益实验](../reports/错误补贴权益控制实验.md)；Twin 两种置乱分别见[已保存预测负对照](../reports/Twin-画像预测置乱负对照.md)与[提示层对照](../reports/Twin-提示层画像置乱对照.md)。画像抽样种子已有固定入口，跨种子目标场景稳定性仍待测量；与真实消费者或成交效果一致性的判断需要外部数据。具体结果见[实验结果索引](experiment-results.md)。

当前 `GET /api/benchmarks` 提供公开任务的数据 Schema、来源、划分与预处理版本；各研究脚本保存冻结协议、原始调用检查点及报告。二分类转化的“冻结预测文件 + 真实标签”独立复算入口为 `POST /api/evaluations/run` 及 `python -m marketbench.evaluation`；营销 A/B 排序的独立复算入口为 `POST /api/evaluations/ranking/run` 及 `python -m marketbench.ranking_evaluation`。报告可从 `GET /api/evaluations/{id}` 读取。UCI 四项留出指标与 Upworthy 排序主要指标分别与原报告完全一致，见 [转化复算](../reports/独立转化评测复算.md)及 [排序复算](../reports/独立营销排序评测复算.md)。

五级意向的独立复算入口现为 `POST /api/evaluations/intent/run` 及 `python -m marketbench.intent_evaluation`，使用同刺激真人五级计数计算 Wasserstein 距离和 KS 相似度，详见 [确定性验证](../reports/五级意向独立评测入口验证.md)。目前只有虚构样例，没有真实中文 SSR 与真人配对数据。

二元随机处理策略的独立复算入口为 `POST /api/evaluations/uplift/run` 及 `python -m marketbench.uplift_evaluation`。冻结策略与独立分组结果通过随机化单位 ID 对齐，以已知分配概率计算 Horvitz–Thompson 策略价值及相对全对照差值；[Hillstrom 留出集](../reports/独立增量策略评测复算.md)已完成真实随机实验复算。该入口不直接观测个体反事实效果，也不证明目标业务随机化或增量有效性。

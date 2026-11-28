# CreativeRanking 图片排序探索实验

日期：2026-11-28。机器结果：[creative-ranking-vision-v1.json](creative-ranking-vision-v1.json)；冻结[样本](creative-ranking-test-sample-v1.json)和[提示协议](creative-ranking-vision-protocol-v1.json)。

## 数据与方法

使用 [CreativeRanking 第三方镜像](https://huggingface.co/datasets/Evan12/CreativeRanking/tree/main)的测试列表和按 ZIP 字节范围读取的图片。官方[代码仓库](https://github.com/alimama-creative/A_Hybrid_Bandit_Model_with_Visual_Priors_for_Creative_Ranking)解释了商品、图片、日期、曝光与点击字段；镜像与原版数据的等同性仍未核实。

原始三切分按商品隔离，但训练与测试复用了 4,075 个图片名。冻结样本时排除训练和验证集出现过的图片。测试商品中，1,066 个商品有至少三张累计曝光达到 1,000 次、且未在开发集出现的图片。按固定哈希顺序贪心选取 30 个商品，并保证样本内部 90 张图片也不重复。每个商品选曝光最多的三张合格图片；**挑选与排序不使用点击数**。选取高曝光商品使此结果只代表该子集。

本机视觉模型 `qwen3.8-27b-gsq-rco` 对每个商品的三张图片做一次零样本排序。图片在提示中的 A/B/C 位置按固定哈希打乱；请求只含图片与排序任务，不含曝光、点击或 CTR。30/30 次响应均为完整 `stop`，可解析为三个字母的全排列；合计 10,984 输入 token、32,565 输出 token，没有发送固定总输出上限。原始调用逐条保存在 J 盘 `data/creative-ranking/vision-calls-v1.jsonl`，报告记录其 SHA-256。

将 15 个日期序号的曝光和点击按图片汇总，计算每个商品的观察 CTR 排名。用商品为抽样单位做 20,000 次 bootstrap；另以独立 Beta(点击+1, 曝光−点击+1) 抽样描述有限点击计数下的排名不确定性。这一后验只反映简化的二项计数模型，没有校正广告投放或流量选择。

## 结果

| 指标 | 视觉模型 | 随机排序参考 |
| --- | ---: | ---: |
| 观察 CTR 第一名命中 | 11/30，36.7%；商品 bootstrap 95% 区间 20.0%—53.3% | 33.3% |
| 计数后验期望第一名命中 | 33.9%；商品 bootstrap 95% 区间 21.5%—47.3% | 33.3% |
| 三张图的两两观察 CTR 顺序 | 41/90，45.6% | 50.0% |
| 后验胜负概率至少 95% 的图片对 | 14/37，37.8% | 50.0% |

第一名的独立复算同样得到 11/30；重复运行评分脚本得到相同报告哈希。30 张最高观察 CTR 图片的 A/B/C 位置分别为 9、9、12，模型首选位置分别为 8、13、9。

这次图片输入没有显示比随机排序清楚的增益。30 个商品太少，且观察点击受到投放和流量机制影响，不能据此判断图片本身的因果点击效果、模型在全量 CreativeRanking 上的能力，也不能迁移为中国家电业务的成交增量。扩大评测前需要核对镜像来源，并设计对投放差异和标签精度更稳健的比较。

随后对同一冻结样本做了[逐日标签与曝光分配核查](CreativeRanking-逐日标签与曝光分配核查.md)：27 个商品满足前后半程各图至少 100 次曝光，其中 19 个商品的最高观察 CTR 图片在前后半程一致；早期 CTR 与后期曝光份额变化的相关区间跨零。该核查只描述观察记录，不改变本次视觉模型的原始 11/30 分数。

## 复算

已冻结材料位于 `reports/`；图片缓存和原始模型调用位于 J 盘忽略目录 `data/creative-ranking/`。在项目根目录运行：

```powershell
.venv\Scripts\python.exe -m scripts.prepare_creative_ranking_sample
.venv\Scripts\python.exe -m scripts.fetch_creative_ranking_sample --items 30 --workers 8
.venv\Scripts\python.exe -m scripts.score_creative_ranking_vision
```

提示协议已冻结，`scripts.evaluate_creative_ranking_vision` 重跑时会跳过已有调用；重新生成不同协议需要另建版本，不能覆盖本次结果。

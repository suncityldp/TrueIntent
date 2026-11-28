# REES46 电子与家电事件：浏览后购买基线

## 来源核查

[REES46 官方数据页](https://data.rees46.com/)提供 `electronics-events.csv.gz` 和独立的 `purchases.csv.gz`。本次评测只使用前者，官方直链为 `https://data.rees46.com/datasets/electronics-events/electronics-events.csv.gz`，21,350,374 字节，SHA-256 为 `cbcbedc28c39a6b2add493bbbd9f71c061ad9d84087b85e64c442e4d47f418e7`。原文件保存在 J 盘 `data/rees46/`，不提交到源码仓库。官方页面允许直接下载，未标出具体数据许可。

来源页称电子与家电行为事件覆盖 2019 年 10 月至 2020 年 2 月；实际文件的 885,129 行覆盖 **2020-09-24 至 2021-02-28 UTC**。因此评测以文件实测日期为准。165 行缺少 `user_session`，未进入候选样本。原始 `user_session` 有 214 个值跨用户复用，按 `user_id + user_session` 组合键处理；其中 10,291 个组合键跨度超过 24 小时，故再以连续事件相隔超过 30 分钟切为一次访问。这是本研究的会话化假设。

另行核查的 `purchases.csv.gz` 为 51,922,546 字节，SHA-256 `c0637b2dfb41644675204950f609bcce892cab3a158a0b2e15043172157ff0e9`，有 2,633,521 行。它与事件文件的**商品 ID 交集为零**，用户 ID 交集仅 10 个，不能按匿名 ID 拼接。其文件时间也与来源页摘要不符，且有 19,631 行落在 1970-01。该独立文件没有参与本次训练或标签构建。

## 样本与方法

一次访问中每个商品的首次 `view` 形成一行；标签为该行之后、同一次访问内同一商品是否出现 `purchase` 事件。原文件有 676,640 行首次浏览候选，24,250 行随后出现购买事件。模型输入仅取首次浏览时的 `category_code`、`brand` 和 `price`；缺失品类或品牌作为明确的缺失类别，价格取对数。用户 ID、商品 ID、加购和未来事件不进模型。

固定 UTC 时间切分：2020-12-31 前的首次浏览用于训练，2021-01-01 起至文件结束前 24 小时用于测试；边界前一日和文件末日留空，减少未观察到后续事件的截断。训练集 408,332 行、13,746 个正例；测试集 262,243 行、10,307 个正例。比较训练集历史购买事件率与品类、品牌、对数价格的 Logistic Regression。主要指标为留出集 Log Loss，辅助指标为 Brier、ROC AUC 和 Average Precision。

## 留出结果

| 方法 | Log Loss ↓ | Brier ↓ | ROC AUC ↑ | Average Precision ↑ |
| --- | ---: | ---: | ---: | ---: |
| 历史购买事件率 | 0.16619 | 0.03779 | 0.5000 | 0.03930 |
| 商品条件 Logistic | 0.16003 | 0.03736 | 0.6572 | 0.06426 |

Log Loss 改善为 **0.00616**；按测试用户重抽样 1,000 次的 95% 区间为 **[0.00559, 0.00668]**。留出集有 4,012 位用户也出现在训练期，故这是时间留出，不是未见用户留出。家电类留出子集有 10,582 行、185 个正例；两方法的 Log Loss 分别为 0.09293 和 0.08181。子集数字仅用于探索性观察。

分离导出的预测与标签分别保存在 `data/rees46/evaluation/predictions.csv` 和 `labels.csv`，SHA-256 见[机器报告](./rees46-electronics-baseline.json)。现有二分类独立复算入口重算的 Logistic / 历史频率 Log Loss 分别为 `0.16002603748386565` / `0.166187944697096`，与原评测数值一致。8780 工作台 API 上传原始 `.gz` 后生成可核验的 Benchmark 运行包，运行 ID `acb00c02-01b2-41bf-aa97-8f3aacab6c34`，原文件 SHA-256 与下载文件一致。

后端全套 171 项测试与前端生产构建通过。隔离浏览器核对“公开数据基线”页显示 262,243 个留出样本、0.1662 / 0.1600 的 Log Loss 及原文件、报告、清单、哈希下载链接；“业务数据导入”页仍显示“还没有业务数据”。公开评测没有写入目标业务批次。

## 未见 SKU 事后诊断

从同一批冻结预测和标签中，筛出 **2021-01-01 UTC 前在原始事件文件任何事件中均未出现**的商品 ID。该口径比“训练案例中没出现”更严格；原模型没有输入商品 ID，也没有根据此分群重新训练或选参。来源、预测和标签在诊断前逐一核对 SHA-256，测试行 ID 与标签再次完整配对。

未见 SKU 子集有 **7,180 款商品、10,742 次首次浏览、248 次后续购买事件**。历史频率与商品条件模型的 Log Loss 分别为 **0.11175 / 0.10947**，改善 **0.00228**；按用户重抽样的 95% 区间为 **[0.00042, 0.00426]**。已出现 SKU 的对应改善为 0.00633。未见 SKU 子集的 10 桶 ECE 为历史频率 0.01058、商品条件模型 0.01060，校准未见改善。完整数值见[诊断 JSON](./rees46-new-sku.json)。这是看过整体留出结果后的分群分析，只说明此公开日志中品类、品牌与价格对未见商品仍有有限预测信号；不充当独立预注册的新商品验收。

诊断重复运行的 JSON 哈希一致；改动冻结预测或标签任一文件均被拒绝。新增 API 的针对性测试 4 项与前端生产构建通过，8780 服务报告接口返回 10,742 行，隔离浏览器核对了工作台的未见 SKU 行数、Log Loss 和区间。

复算命令：

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe -m marketbench.rees46_diagnostics --source data\rees46\electronics-events.csv.gz --predictions data\rees46\evaluation\predictions.csv --labels data\rees46\evaluation\labels.csv --baseline-report data\rees46-baseline.json --output data\rees46-new-sku.json
```

## 复现与适用范围

在项目根目录执行：

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe -m marketbench.download rees46-electronics
.\.venv\Scripts\python.exe -m marketbench.rees46 --output data\rees46-baseline.json --artifacts-dir data\rees46\evaluation
.\.venv\Scripts\python.exe -m marketbench.evaluation data\rees46\evaluation\predictions.csv data\rees46\evaluation\labels.csv --output data\rees46\evaluation\independent.json
```

这是 REES46 事件日志的**购买事件预测**，来源没有完整页面素材、随机营销分组或支付凭证。它验证了商品条件字段在该数据的时间留出中优于总体历史率，不能推导中国家电营销的实际支付 CVR、SSR 增量或因果 Lift。目标业务验收仍需同一商品与方案的原始素材、流量、支付、成本和分组记录。

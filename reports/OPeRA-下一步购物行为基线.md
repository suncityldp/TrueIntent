# OPeRA 下一步购物行为基线

## 数据与口径

来源为 [OPeRA 官方数据卡](https://huggingface.co/datasets/NEU-HAI/OPeRA)和同一仓库的 `OPeRA_filtered` 七个 Parquet 文件。固定仓库版本 `6f26a2c5cc69084f1714e39db9776e61791344d6`，逐文件 SHA-256 记录在 [评测 JSON](./opera-behavior-baseline.json)。原文件保存在 J 盘 `data/opera/OPeRA_filtered/`，不提交到源码仓库。

训练集有 437 个会话、4,864 个动作，测试集有 90 个会话、992 个动作。动作和会话计数逐项一致，`action_id` 无重复，训练与测试的 `session_id` 无交集。用户 ID 有 12 位跨分区出现，因此官方分区只支持**会话留出**，不支持声称对未见用户的泛化。七个文件的用户 ID 合并去重为 52 位；官方数据卡写 51 位，此处按文件实测值报告，差异未归因。

目标为预测筛选版动作的下一类别，共 15 类。输入只使用同会话**上一动作类别**；会话起点使用单独的起始标记。训练集的动作总体频率与一阶转移频率均加一平滑，测试动作按时间逐条评分。当前页面、商品、画像和目标动作均未进入模型输入。`purchase` 类别是购买意向按钮点击，官方定义包含加购，测试集有 50 次，不能解释为已支付订单。

## 留出结果

| 方法 | 下一动作 Log Loss ↓ | Top-1 准确率 ↑ |
| --- | ---: | ---: |
| 训练集历史频率 | 2.5246 | 18.95% |
| 一阶行为转移 | 1.7569 | 45.16% |

一阶转移相对历史频率的 Log Loss 改善为 **0.7677**；按测试会话重抽样 2,000 次的 95% 区间为 **[0.6671, 0.8753]**。区间的重抽样单位是会话，同一用户的跨会话相关性未单独建模。该结果说明上一动作类别在此公开数据的下一动作预测中有用，尚未验证页面内容理解、消费者画像或 LLM 多轮模拟的增益。

## 复现与适用范围

在项目根目录执行：

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe -m marketbench.download opera-behavior
.\.venv\Scripts\python.exe -m marketbench.behavior --output data\opera-behavior-baseline.json
```

下载命令固定版本并核验七个文件的 SHA-256；已有文件只核验，不重复下载。评测报告的 `sha256` 是七个来源文件路径、摘要和字节数形成的清单摘要。页面从 J 盘 `data/opera-behavior-baseline.json` 读取结果，[源码仓库留存的报告](./opera-behavior-baseline.json)用于核对。

验证：七文件 `--verify-only` 返回 `verified_existing`，清单 SHA-256 与评测报告一致；后端全套 169 项测试、前端生产构建通过。8780 服务上的 `GET /api/benchmarks/opera-behavior` 返回 992 个留出动作及上述指标。

数据是英语 Amazon 购物交互轨迹；官方数据卡列 CC BY 4.0，同时注明数据用于研究。当前只作公开 BehaviorBench 探索评测。这项结果不代表中国家电营销的支付转化、文案效果或因果增量。目标业务验收仍需可对应的真实商品刺激、流量、支付与成本记录。

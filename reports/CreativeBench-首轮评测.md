# CreativeBench 首轮探索性评测

数据来自 Upworthy Research Archive 官方探索集：22,666 条素材记录，归属 4,873 个原始标题实验。档案同时记录标题和图片 ID；本轮只比较同一实验、同一图片下的标题。原始 CSV 的 SHA-256、筛选计数和完整指标见 [数值报告](upworthy-exploratory-baseline.json)。

官方在 2024 年指出，2013 年 6 月 25 日至 2014 年 1 月 10 日的部分实验可能存在随机分配问题。当前探索集文件没有更新后的风险字段，因此程序按素材创建日期排除该时段及日期缺失的整个实验。每个剩余实验按同图可用标题数及图片 ID 确定一个图片组，再按标题文本选前两条；配对选择不使用曝光或点击结果。得到 1,804 组可比较实验。

训练与留出数据按文章导语及重复标题分组，原始实验 ID、相同导语和完全相同标题均没有跨分区。训练集 1,357 组，留出集 447 组。模型只用训练集标题构建 TF-IDF，并以成对文本差训练对称 Logistic Regression。主要指标是每组实验的观测点击率决策损失，单位为百分点。

| 方法 | 观测胜者准确率 | 平均观测决策损失 |
| --- | ---: | ---: |
| 随机选择期望 | 50.0% | 0.2104 个百分点 |
| 选择较短标题 | 45.0% | 0.2299 个百分点 |
| 成对 TF-IDF + Logistic | 55.3% | 0.1666 个百分点 |
| Nomic 分类向量 + 成对 Logistic | 55.9% | 0.1671 个百分点 |

TF-IDF 模型相对随机选择期望的决策损失改善为 0.0437 个百分点。按原始实验重采样的 95% Bootstrap 区间为 0.0177～0.0720 个百分点。447 组留出实验中有 305 组的观测点击率差未超过约 1.96 倍标准误，因此单组胜负标签含有明显抽样噪声。整轮仍是探索性评测；这些结果也没有直接验证中国家电营销效果或 AI 消费者特征的增量。

向量对照复用相同的 1,357/447 组划分，以本机 `nomic-embed-text-v1.5` 对 3,535 条唯一标题编码。按[模型官方说明](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5)使用 `classification: ` 前缀。成对向量差用与 TF-IDF 相同的对称 Logistic 训练。向量模型相比 TF-IDF 的平均观测决策损失改善为 -0.00048 个百分点；按留出实验配对重采样的 95% 区间为 [-0.03366, 0.03482] 个百分点，没有显示可判定的增益。完整数值见[向量对照 JSON](upworthy-embedding-baseline.json)，本机编码缓存保存在 `data/upworthy/headline-classification-embeddings.npz`。

复算：

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -c "from pathlib import Path; from marketbench.creative import evaluate; print(evaluate(Path('data/upworthy/exploratory.csv').read_bytes()))"
```

数据与风险口径：[Upworthy 官方档案](https://upworthy.natematias.com/about-the-archive)、[2024 年更新说明](https://upworthy.natematias.com/2024-06-upworthy-archive-update.html)。

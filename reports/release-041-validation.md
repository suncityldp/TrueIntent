# TrueIntent 0.4.1 独立验证

## Upworthy 点击预测

实验开始前固定三组模型。开发样本为官方探索集的 120 组实验，外部评测用官方确认集的 60 组实验，实验 ID 无交集。外部样本有 208 个方案、450,237 次曝光。三个模型都使用 CatBoost 和 Platt 校准。Direct 与 SSR 共享同一次 Qwen3-1.7B 回答，Direct 取回答中的五级评分，SSR 用 BGE-M3 对同一条自然回答做五级映射。外部测试标签只在预测完成后用于计分。 [Upworthy Research Archive](https://osf.io/jd64p/)

| 模型 | 每曝光 Log Loss | 相对基线差值 | 按实验配对重抽样 95% 区间 |
| --- | ---: | ---: | ---: |
| 结构化基线 | 0.041296 | — | — |
| 结构化 + Direct | 0.041226 | −0.000070 | [−0.000145, +0.000005] |
| 结构化 + SSR | 0.041211 | −0.000084 | [−0.000175, +0.000003] |

两种 AI 特征的点估计均改善，两个区间均跨零。这批样本无法确定增量方向。实验是历史标题点击回放，特征生成发生在本次复测期间。目标业务的支付和利润增量仍待同源投放数据验证。

## 中文空调同文案 A/A

固定 Qwen3-1.7B、BGE-M3、`zh-v0.2` 锚点和同一款 ¥2,999 空调文案。对 24 画像做六轮独立 A/A，再用同批回答按六类人群计算均衡的 6、12、24 画像嵌套子样本。子样本按轮次轮换，总计 288 次聊天调用。各画像等权。

| 画像数 | 六轮平均绝对分差 | 六轮最大绝对分差 |
| ---: | ---: | ---: |
| 6 | 0.105 | 0.632 |
| 12 | 0.131 | 0.314 |
| 24 | 0.100 | 0.273 |

增大面板后最大波动回落，平均波动未呈单调下降。这组结果限于同一刺激、同一模型和六轮对照。

## 复跑

从官方归档下载探索集与确认集。使用兼容 OpenAI 的本地服务加载 Qwen3-1.7B 与 BGE-M3，再按实际模型 ID 运行下方命令。不同模型构建或采样轮次可能得到不同实测值。两份源文件的 SHA-256、实验组 ID、执行前保存的协议与各产物指纹均已记录。 [探索集](https://osf.io/download/3vqmp/) · [确认集](https://osf.io/download/vy8mj/) · [数值记录](release-041-validation.json)

```bash
PYTHONPATH=backend python scripts/evaluate_release_041.py \
  --exploratory data/upworthy/exploratory.csv \
  --confirmatory data/upworthy/confirmatory.csv \
  --chat-model trueintent-qwen3-1.7b --embedding-model trueintent-bge-m3 \
  --output data/verification/release-041-rerun
```

# MarketBench V0.1

中文营销方案实验台。当前输出为探索性购买意向；公开 UCI 基线是独立的购物会话购买预测任务。

## 启动（Windows PowerShell）

```powershell
cd J:\AI\Codex\MarketBench
python -m venv .venv
$env:PIP_CACHE_DIR = 'J:\AI\Codex\MarketBench\.pip-cache'
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
$env:npm_config_cache = 'J:\AI\Codex\MarketBench\.npm-cache'
npm install
npm run build
cd ..
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m uvicorn marketbench.api:app --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000`。开发前端可在 `frontend` 目录运行 `npm run dev`，打开 `http://127.0.0.1:5173`。

## 模型连接

填入兼容 OpenAI `/chat/completions` 与 `/embeddings` 的 `/v1` 地址、聊天模型 ID 和向量模型 ID。Embedding 可使用独立地址和密钥；同地址且未单独填写密钥时复用聊天密钥。密钥只在当次请求中使用，不写入实验库。默认商品、营销方案与消费者都是演示输入，应替换成真实实验材料。

每位消费者对每个方案独立调用一次聊天模型；执行次序由种子随机化。有效反应统一批量向量化，再对两套中文五级锚点按 SSR 公式计分。只有所有方案都成功的消费者进入配对汇总；失败项和原始响应保留供排查。实验默认存于 `data/marketbench.sqlite3`，可用 `MARKETBENCH_DB` 改到 J 盘其他位置。

SSR 数值转换参照 [官方实现](https://github.com/pymc-labs/semantic-similarity-rating/blob/main/semantic_similarity_rating/compute.py)：平移后的余弦相似度减去该套五级锚点最小值，加入 `epsilon=1e-6` 后归一化；两套锚点的分布取均值。固定向量测试覆盖公式与温度缩放。中文锚点的测量有效性尚待真实中文标注验证。

结果页可按方案录入真实曝光、点击、独立访客和支付用户计数，关联到保存的素材快照。系统据此展示观测 CTR 与支付 CVR。用户提供的计数与实验分组尚未独立核验，不作为因果增量证据。

## 公开数据入口

从 [UCI 官方数据页](https://archive.ics.uci.edu/dataset/468/online)下载 `online_shoppers_intention.csv`，在“公开数据基线”上传。报告保存到 `data/uci-baseline.json`。基线只用会话入口背景字段；标签为 Revenue。它不支持推断家电营销方案的真实 CTR、CVR 或因果增量。

从 [Upworthy 官方档案](https://upworthy.natematias.com/about-the-archive)取得探索集 `upworthy-archive-exploratory-packages-03.12.2020.csv`，也可在同页上传。程序按官方 2024 年风险更新排除可能受影响的时间段与创建日期缺失的实验，只比较同图标题；训练/测试按文章导语与重复标题隔离。首轮结果见 [CreativeBench 报告](reports/CreativeBench-首轮评测.md)。

从 [scikit-uplift 的 Hillstrom 数据说明](https://www.uplift-modeling.com/en/v0.3.0/api/datasets/fetch_hillstrom.html)取得 `hillstorm_no_indices.csv.gz`，在同页上传。程序使用随机邮件实验的历史客户属性，以独立留出集评估不发邮件、训练集最优固定方案和个性化 T-Learner；结果见 [UpliftBench 报告](reports/Hillstrom-首轮评测.md)。三个任务由 `/api/benchmarks` 注册，报告保留来源、SHA-256、独立统计单位和适用范围。

## 验证

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m pytest backend\tests -q
cd frontend
npm run build
```

当前 SSR 中文锚点属于待验证版本。后续需用真实中文消费者回答、商品刺激和对应 Likert 标签确认测量有效性，并使用真实营销结果确认排序与转化预测能力。路线及验收标准见 [PLAN.md](PLAN.md)。

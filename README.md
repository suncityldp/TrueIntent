# MarketBench

中文营销方案实验台与真实数据校准评测平台。工作台分为 **方案对比**、**历史记录**、**业务建模** 与 **基准与诊断** 四个核心工作区，模型连接统一在右上角抽屉中配置（支持一键探测本机 OpenAI-compatible 服务，并通过 `/api/presets` 加载中国家电预设模板）。当前消费者模拟输出为探索性购买意向，尚未校准为真实支付概率；公开基准为各自独立的公开数据集任务。

## 中文 SSR 根因诊断与向量模型评测

如使用本地或在线中文向量模型，可用内置的 60 条 9 类中文家电压力语料（`examples/zh-ssr-diagnostic-corpus.json`）在正式实验前检测是否存在极性塌缩或单调性失效：

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m marketbench.ssr_diagnostics audit-controls --output reports\ssr-root-cause-audit.json
.\.venv\Scripts\python.exe -m marketbench.ssr_diagnostics benchmark-embedding --base-url http://127.0.0.1:1234/v1 --model <你的中文向量模型ID>
```

详细取证见 [SSR 中文测量失真根因诊断](reports/SSR-中文测量失真根因诊断.md)。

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

依赖安装及前端构建完成后，可在项目根目录运行 `powershell -ExecutionPolicy Bypass -File scripts/start-marketbench.ps1` 一键启动。启动脚本固定监听本机 `127.0.0.1`；端口及数据库路径可把 [.env.example](.env.example) 复制为 `.env` 后修改，临时端口可用 `-Port 8777` 指定。相对数据库路径按项目根目录解析，当前项目根目录位于 J 盘。模型密钥仍在工作台按次输入，不写入 `.env`。

## 模型连接

填入兼容 OpenAI `/chat/completions` 与 `/embeddings` 的 `/v1` 地址、聊天模型 ID 和向量模型 ID。Embedding 可使用独立地址和密钥；同地址且未单独填写密钥时复用聊天密钥。密钥只在当次请求中使用，不写入实验库。默认商品、营销方案与消费者都是演示输入，应替换成真实实验材料。

运行前页面显示预计聊天调用数（消费者数 × 方案数）。可设置 1～8 个并发聊天调用和每次模型请求的超时秒数；默认串行、120 秒。可选的聊天调用次数预算低于预计工作量时会拒绝创建任务，失败项重跑也受同一预算约束。这些参数随运行快照保存，恢复任务须沿用原配置；预算不限制单次模型的总输出 token。

每条新模型响应保留请求哈希和原始响应；任务恢复会校验后复用已保存结果，重放按钮只用历史响应与向量计算，不产生新模型调用。当前不跨实验自动复用同名模型的响应。页面的货币成本在接口未报告账单时显示“未报告”，实际调用数、Token 和延迟另行保存。

商品区设置默认实际到手价和权益；若比较方案本身的价格或服务条件，在对应方案中勾选“使用不同的实际价格或权益”并填写完整条件。该条件随方案保存，消费者提示只接收该方案的实际价格和权益；未勾选的方案沿用商品默认值。文案中的价格和承诺仍须与真实规则核对，输入框不会自动把优惠试算结果绑定到方案。

若向量模型要求任务前缀，在“向量任务前缀”填写准确字符串，回答与两套中文锚点会使用同一前缀。例如 [Nomic Embed Text v1.5 模型说明](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5)要求分类向量使用 `classification: `（含末尾空格）。向量模型的语言适配性及中文锚点效果需要独立验证。

每位消费者对每个方案独立调用一次聊天模型；运行种子将执行次序随机化。另可在人群页按同一输入种子对已设定面板做加权有放回抽样。模型提示只放当前营销文案，不放内部方案 ID 或运营命名；新实验记录 `prompt_version=zh-consumer-stimulus-v2`，旧实验保留原始提示供追溯。有效反应统一批量向量化，再对两套中文五级锚点按 SSR 公式计分。只有所有方案都成功的消费者进入配对汇总；失败项和原始响应保留供排查。实验默认存于 `data/marketbench.sqlite3`，可用 `MARKETBENCH_DB` 改到 J 盘其他位置。

工作台从 `POST /api/runs` 启动持久化任务，每条消费者响应写入 SQLite。`GET /api/runs/{id}` 查看进度，完成后 `GET /api/runs/{id}/results` 获取结果；`POST /api/runs/{id}/cancel` 在当前模型调用保存后取消。服务重启会将未完成任务标为 `interrupted`，在页面填写原模型所需密钥后点击“从已保存响应继续”，或向 `POST /api/runs/{id}/resume` 提交原 Provider 配置。密钥不保存。浏览器刷新后通过本地任务 ID 重连；“历史实验”的未完成任务列表也可找回中断、失败或取消的任务，对应只读接口为 `GET /api/runs`。同一时间只运行一个持久化消费者任务。旧的同步 `POST /api/experiments` 仍保留供脚本兼容。

## 冻结预测独立复算

二分类转化评测将预测和标签分别保存为 UTF-8 CSV。预测文件列为 `id,probability`，可加 `baseline_probability`；标签文件列为 `id,label`，其中标签只能为 `0` 或 `1`。两文件 ID 必须完全一致且各自唯一。`POST /api/evaluations/run` 接收 multipart 的 `predictions` 和 `labels`，`GET /api/evaluations/{id}` 读取报告与来源哈希；原始字节保存在本机 SQLite。CLI 用法：

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m marketbench.evaluation predictions.csv labels.csv --output data\evaluations\my-evaluation.json
```

用已保存 UCI 模型导出留出预测与分离标签的可复现命令和指标见 [独立复算报告](reports/独立转化评测复算.md)。该评测器只复算指标，不调用或训练预测模型；输入文件的外部冻结时间和业务来源仍须独立核验。

营销 A/B 排序使用预测文件 `id,choice`（`A` 或 `B`）及独立计数文件 `id,impressions_a,clicks_a,impressions_b,clicks_b`。可用 `python -m marketbench.ranking_evaluation choices.csv counts.csv --output data\evaluations\ranking.json` 复算，或向 `POST /api/evaluations/ranking/run` 上传同名 multipart 字段。Upworthy 447 组留出的来源哈希、导出命令及与原报告逐项对照见 [排序复算报告](reports/独立营销排序评测复算.md)。

五级意向分布使用预测文件 `id,p1,p2,p3,p4,p5`，真人标签文件为 `id,count_1,count_2,count_3,count_4,count_5`。可用 `python -m marketbench.intent_evaluation probabilities.csv human-counts.csv --output data\evaluations\intent.json`，或向 `POST /api/evaluations/intent/run` 上传 `predictions` 和 `labels`。报告按有序五级分布复算 Wasserstein 距离、KS 相似度及刺激级区间；当前只有[虚构样例验证](reports/五级意向独立评测入口验证.md)，实际中文 SSR 效度仍待真人同刺激标签。

二元随机处理策略使用冻结的 `id,choice`（`1` 为处理、`0` 为对照）及独立实验文件 `id,treatment,outcome,propensity`。可用 `python -m marketbench.uplift_evaluation choices.csv randomized-outcomes.csv --output data\evaluations\uplift.json`，或向 `POST /api/evaluations/uplift/run` 上传 `predictions` 和 `labels`。评测按已知分配概率复算策略价值及相对全部对照的差值；[Hillstrom 留出集复算](reports/独立增量策略评测复算.md)展示了完整导出过程和结果。

若有消费者未完成所有方案，结果页还显示完整配对权重占比与各人群的保留人数、权重占比，以检查缺失是否改变人群构成。历史实验可通过重放重新计算这项诊断。

“营销方案”区可使用已配置的聊天模型生成 1～6 条文案草稿。请求只包含当前商品事实、已有方案和所需数量，不设置固定总输出上限；返回草稿标记为模型生成、待核对。选用后保留来源，可修改文案，再与原方案一起运行配对实验。结果页按本轮完整配对消费者的 SSR 意向分数展示探索性初筛顺序。生成文案的价格、资格和服务承诺应按原始商品资料核对；初筛顺序不表示实际点击或支付胜负。接口为 `POST /api/variants/generate`，本机现场验证见 [自动变体初筛验证](reports/自动变体初筛验证.md)。

正式独立评测前，用[预注册配置示例](examples/preregistration-example.json)填写任务书 5.7 节的研究假设、数据与划分版本、预测时点、主指标、最小有效改善、样本量、预算及接受规则。示例含“待填”字段且标记 `exploratory`，仅演示格式。冻结与复核命令：

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m marketbench.preregistration freeze path\to\protocol.json
.\.venv\Scripts\python.exe -m marketbench.preregistration verify data\protocols\your-experiment-id.json
```

同一实验 ID 只能由该命令首次写入；记录包含 UTC 冻结时间、协议及整条记录的 SHA-256。`formal` 协议必须事先填写最小有效改善和所需样本量。此工具冻结本地研究配置，正式研究还须核验数据版本、分区及预测时间与外部记录的对应关系。

每条新模拟记录保存聊天调用耗时和服务端返回的 Token 用量；实验结果汇总尝试/成功调用次数、已报告的输入与输出 Token、聊天总耗时，以及 Embedding 的调用次数、输入条数和耗时。Token 只合计服务端实际报告的调用，不据此推算未报告用量。

同文案 A/A 稳定性控制实验的冻结输入在 [A/A 协议](reports/aa-stability-protocol.json)，执行脚本为 `scripts/evaluate_aa_stability.py`。两套方案的消费者可见文案完全相同，六次运行各包含三位合成消费者的独立配对调用。A/A 与语义等价候选文案均已完成本机模型运行，结果、逐轮差值及适用范围见 [稳定性控制报告](reports/消费者模拟稳定性控制实验.md)。

语义等价控制使用同一脚本和 [语义等价协议](reports/semantic-equivalence-protocol.json)：`python scripts/evaluate_aa_stability.py --protocol reports/semantic-equivalence-protocol.json`。两句文案的价格、服务和补贴资格条件相同，语序与同义说法不同；原始调用保存在 `data/aa/semantic-equivalence-runs.jsonl`，汇总输出为 `reports/semantic-equivalence.json`。该实验检查模型对改写的稳定性，文案的真人感知等价性尚未验证。

已用本机 LM Studio 端口 1235 实测两次聊天、一次批量向量调用、SSR、SQLite 保存与重放；运行条件和用量见 [本地模型端到端验证](reports/本地模型端到端验证.md)。端口及模型 ID 应按当前服务填写。

SSR 数值转换参照 [官方实现](https://github.com/pymc-labs/semantic-similarity-rating/blob/main/semantic_similarity_rating/compute.py)：平移后的余弦相似度减去该套五级锚点最小值，加入 `epsilon=1e-6` 后归一化；两套锚点的分布取均值。固定向量测试覆盖公式与温度缩放。中文锚点的测量有效性尚待真实中文标注验证。

`scripts/verify_ssr_reference.py` 可对下载的官方 `compute.py` 直接调用原函数，用固定向量比较本项目输出；本次两种输入的最大绝对差为 `1.39e-17`，来源文件哈希及逐项分布见 [官方数值对照](reports/ssr-official-check.json)。这只验证算法数值，中文锚点仍需真人标签验证。

结果页可按方案录入真实曝光、点击、独立访客和支付用户计数，关联到保存的素材快照；若有随机分配记录，还可同时录入分配人数及单位。系统展示观测 CTR、支付 CVR 和支付用户数/分配人数。用户提供的计数与实验分组尚未独立核验，不作为因果增量证据。

同一方案再次录入结果时，页面显示最新版，旧计数保留在追加式修订记录中。结果页可按方案查看历史，接口为 `GET /api/experiments/{experiment_id}/outcomes/{variant_id}/history`；每次新保存记录版本 ID 与保存时间。升级前已有的旧结果仍可读取，首次修订时会作为保存时间未知的旧版记录写入历史。

全部方案的结果具有相同统计窗口、归因窗口和数据来源且各有非零访客时，页面会从最新结果版本复算意向初筛与观测支付率的描述性排序对照；接口为 `GET /api/experiments/{experiment_id}/outcome-analysis`。报告给出首选方案是否与观测最高支付率一致、观测决策损失及两两顺序一致数。结果修订后自动更新，报告保留引用的结果版本 ID。SSR 意向未经支付概率校准，所以这里不计算 CTR/CVR 预测误差或因果 Lift；条件不齐时页面显示具体原因。口径及隔离验证见[方案意向与结果回流复盘验证](reports/方案意向与结果回流复盘验证.md)。

实验若有失败的消费者请求，结果页可点击“只重跑失败项”。`POST /api/experiments/{experiment_id}/retry-failed` 使用原实验的模型地址、模型 ID、Embedding 前缀及采样参数，只接收当次所需密钥；原成功记录不重调，旧失败尝试保留在逐人反应中，重跑后重新计算完整配对汇总和累计用量。HTTP 成功但聊天正文无效时，已收到的原始响应及服务端报告的 Token 也保留在失败尝试中，计入累计用量，见[失败响应 Token 用量验证](reports/失败响应Token用量留痕验证.md)。预测已锁定或录入真实结果的实验不能重跑，以保持历史预测快照。接口和并发锁定检查见 [失败项重跑验证](reports/失败项定向重跑验证.md)。这一入口处理已保存实验中的失败项；运行中的逐条持久化、取消及程序重启恢复见 [长任务恢复验证](reports/长任务恢复验证.md)。

结果页可在录入真实结果前点击“锁定当前预测快照”，或调用 `POST /api/experiments/{experiment_id}/lock`。锁定凭证含 UTC 时间及完整实验快照 SHA-256，重复调用不产生新凭证；已录入结果的实验不能补锁。`GET /api/experiments/{experiment_id}` 返回凭证及当前快照哈希匹配状态。真实结果保存时关联锁定凭证；快照不匹配则拒绝写入。该本地留痕须与外部投放、实验分组和上线时间记录核对，才可评估前瞻性。

## 公开数据入口

### 下载与校验

注册表中的 UCI、Upworthy、Hillstrom、Taobao、Twin、OPeRA 和 REES46 七项公开任务可按冻结来源地址及 SHA-256 下载；已有文件只核验，不重复下载。先设置 `PYTHONPATH=backend`，再运行：

```powershell
.\.venv\Scripts\python.exe -m marketbench.download uci
.\.venv\Scripts\python.exe -m marketbench.download twin-persona
.\.venv\Scripts\python.exe -m marketbench.download upworthy --verify-only
.\.venv\Scripts\python.exe -m marketbench.download opera-behavior
.\.venv\Scripts\python.exe -m marketbench.download rees46-electronics
```

命令可选数据集 ID 为 `uci`、`upworthy`、`hillstrom`、`taobao-intent`、`twin-persona`、`opera-behavior`、`rees46-electronics`。`--verify-only` 不访问网络，也不写清单；正常模式把来源地址、文件哈希、时间与可供 Benchmark 使用的文件路径写入 `data/download-manifests/`。UCI 自动从官方 ZIP 提取 CSV，Twin 把三份固定版本文件整理为上传 ZIP；OPeRA 核验七个 Parquet 原文件，REES46 核验官方事件压缩包。发现已有文件或新下载文件与冻结哈希不一致时，命令报错且不覆盖现有文件。Taobao 的原始文件仅留本机研究使用；CreativeRanking 第三方镜像尚未核实为官方原版，暂不纳入此获取入口。核验记录见[公开数据获取验证](reports/公开数据获取验证.md)、[OPeRA 行为基线](reports/OPeRA-下一步购物行为基线.md)和[REES46 事件基线](reports/REES46-电子家电事件转化基线.md)。

从 [UCI 官方数据页](https://archive.ics.uci.edu/dataset/468/online)下载 `online_shoppers_intention.csv`，在“公开数据基线”上传。每次新上传会连同原始文件、报告、数据划分和预处理版本保存为独立运行；此前的 `data/uci-baseline.json` 保留为旧版固定报告。基线只用会话入口背景字段；标签为 Revenue。同一留出集比较历史频率、Logistic、训练分区内五折 Platt 和 CatBoost。CatBoost 的 Log Loss 略低于 Logistic，但配对区间跨过零；结果见 [UCI CatBoost 对照](reports/UCI-CatBoost-对照.md)。该任务不支持推断家电营销方案的真实 CTR、CVR 或因果增量。

保存当前未校准 UCI 基线模型：

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m marketbench.uci_artifact data\uci\online_shoppers_intention.csv data\models
```

命令将完整预处理与 Logistic 管线及其数据哈希、特征、划分、指标和环境版本存入 J 盘的 `data/models/`。本机重载预测的一致性由测试验证；这是公开会话任务的研究模型，不是家电营销支付预测模型。

从 [Upworthy 官方档案](https://upworthy.natematias.com/about-the-archive)取得探索集 `upworthy-archive-exploratory-packages-03.12.2020.csv`，也可在同页上传。程序按官方 2024 年风险更新排除可能受影响的时间段与创建日期缺失的实验，只比较同图标题；训练/测试按文章导语与重复标题隔离。本机还用 Nomic 分类向量在同一划分上复算了成对排序基线；初始结果见 [CreativeBench 报告](reports/CreativeBench-首轮评测.md)，439 组本机 LLM 同批对照见 [独立留出报告](reports/CreativeBench-Upworthy-LLM独立留出.md)。

从 [scikit-uplift 的 Hillstrom 数据说明](https://www.uplift-modeling.com/en/v0.3.0/api/datasets/fetch_hillstrom.html)取得 `hillstorm_no_indices.csv.gz`，在同页上传。程序使用随机邮件实验的历史客户属性，以独立留出集评估不发邮件、训练集最优固定方案和个性化 T-Learner；结果见 [UpliftBench 报告](reports/Hillstrom-首轮评测.md)。

从 [Taobao Serendipity Dataset 官方仓库](https://github.com/greenblue96/Taobao-Serendipity-Dataset)取得 `umap2020_TSD_Wang.csv`，在同页上传。IntentBench 比较真人五级购买意向、九项问卷与记录点击的关系；`Purchased` 只有 10 个正例且合并购买和加购，不做支付预测。来源限制再分发及未经许可的商业使用；原始文件留在本机，不随本仓库分发。结果见 [IntentBench 报告](reports/IntentBench-首轮评测.md)。

从 [Twin-2K-500 官方文件页](https://huggingface.co/datasets/LLM-Digital-Twin/Twin-2K-500/tree/main/question_catalog_and_human_response_csv)下载 `wave1_3_response.csv`、`wave4_response.csv` 和 `question_catalog.json`，把这三个文件放在 ZIP 根目录后上传。PersonaBench 的真人重测基线见 [首轮报告](reports/PersonaBench-首轮评测.md)，同预算本机画像对照见 [Twin LLM 报告](reports/PersonaBench-Twin-LLM对照.md)。

OPeRA 使用本地七文件评测命令 `python -m marketbench.behavior --output data/opera-behavior-baseline.json`，结果见 [BehaviorBench 报告](reports/OPeRA-下一步购物行为基线.md)。REES46 的官方 `electronics-events.csv.gz` 可在“公开数据基线”上传；也可运行 `python -m marketbench.rees46 --output data/rees46-baseline.json --artifacts-dir data/rees46/evaluation`，再对分离的预测与标签运行 `marketbench.evaluation`。结果及事件日期与来源页文字不一致的核查见 [REES46 报告](reports/REES46-电子家电事件转化基线.md)。七个可获取任务由 `/api/benchmarks` 注册，报告保留来源、SHA-256、统计单位和适用范围。

REES46 的未见 SKU 事后诊断使用已冻结的预测与标签，命令为 `python -m marketbench.rees46_diagnostics --source data/rees46/electronics-events.csv.gz --predictions data/rees46/evaluation/predictions.csv --labels data/rees46/evaluation/labels.csv --baseline-report data/rees46-baseline.json --output data/rees46-new-sku.json`。诊断结果在同一 [REES46 报告](reports/REES46-电子家电事件转化基线.md)中说明。

CreativeRanking 的[官方代码仓库](https://github.com/alimama-creative/A_Hybrid_Bandit_Model_with_Visual_Priors_for_Creative_Ranking)要求另行下载原始图片与列表；当前官方天池旧详情入口未返回数据。已核验第三方镜像的列表、图片目录和跨切分复用，冻结 30 商品、90 张无跨切分复用图片完成零样本探索评测，并按 15 个日期序号检查同一样本的 CTR 标签稳定性与曝光分配；镜像与官方原版的等同性尚未证实。上传接口仍拒绝将未核验文件作为正式评测。见[数据可得性核查](reports/CreativeRanking-数据可得性核查.md)、[图片排序探索实验](reports/CreativeRanking-图片排序探索实验.md)和[逐日标签核查](reports/CreativeRanking-逐日标签与曝光分配核查.md)。

`GET /api/benchmarks` 同时列出输入 Schema、划分与预处理版本、许可和任务范围。新上传的评测文件在报告中记录字节数和独立运行 ID；`GET /api/benchmark-runs` 列出运行历史，`GET /api/benchmark-runs/{id}` 核验清单、原文件和报告哈希，`/files/{filename}` 下载原文件及评测产物。`GET /api/benchmarks/{dataset}` 显示最新运行；启用独立运行前的固定报告仍可从 `GET /api/benchmarks/{dataset}/legacy` 读取。旧报告缺少原始字节数时注册表该字段为空。验证见[公开 Benchmark 原文件与历史留存](reports/公开Benchmark原文件与历史留存验证.md)。

商品购买题的 LLM 对照协议已冻结在 `reports/twin-purchase-llm-protocol.json`，代码为 `scripts/evaluate_twin_purchase_llm.py`。它在参与者隔离的第四轮留出集中比较无画像和“本人早期其他商品题回答”两种条件，各 144 次本机调用；目标商品的本人早期答案仅作为重测参照，不进入提示词。288 次调用均已完成，原始调用逐次保存在本机 `data/twin/purchase-llm-calls.jsonl`，结果与适用范围见 [Twin LLM 报告](reports/PersonaBench-Twin-LLM对照.md)。

四项本机研究均已完成：Upworthy 独立留出、Twin 商品购买题 LLM 对照、A/A 和语义等价候选控制。执行脚本为 `scripts/run_frozen_llm_evaluations.ps1` 与 `scripts/run_semantic_after_sequence.ps1`。报告在“公开数据基线 → 本机模型研究对照”查看，也可读取 `/api/research/upworthy-llm-holdout`、`/api/research/twin-purchase-llm`、`/api/research/aa-stability` 和 `/api/research/semantic-equivalence`。

## 业务数据批量导入

“业务数据导入”接受 UTF-8 CSV、XLSX、JSON 和 Parquet。字段和两行**虚构示例**见 [基础业务数据](examples/business-data-example.csv)；[带对照标记的结果样例](examples/business-outcome-labeled-example.csv)、[扩展结果字段样例](examples/business-outcome-extended-example.csv)与[事前输入样例](examples/business-prediction-input-example.csv)的稳定 ID 一致。另有[四行分群结果样例](examples/business-segmented-outcome-example.csv)，同一 A/B 方案按两个分群分别统计。XLSX 使用首个工作表及首行表头，JSON 使用行对象数组或 `{"rows":[...]}`，Parquet 使用同名列。每行同时记录上线前可见的商品及营销素材、流量条件、结果统计窗口和原始计数；案例、实验、方案、商品、人群、分群、渠道、流量来源、素材版本、统计窗口、归因窗口及统计单位共同界定一条记录。`assigned_users`、`assignment_unit`、`audience_id`、`segment_id`、`experiment_id`、`measurement_unit`、`treatment_assignment`、`unique_exposed_users`、`add_to_cart_users`、`paid_order_count`、`gmv`、`refund_amount`、`total_cost` 和 `currency_code` 均为可选列，其余列必填。多方案配对要求实验标识、分群、归因窗口、统计单位及分配单位一致。`available_at` 必须不晚于 `measurement_start`。检查页报告逐行问题；只有全文件有效才会保存到本地 SQLite，重复文件按 SHA-256 幂等处理。原始文件字节保存在同一数据库，可从 `/api/business-data/imports/{sha256}/raw` 原样取回；规范化记录在 `/api/business-data/imports/{sha256}/rows`，批次列表在 `/api/business-data/imports`。导入记录标记为用户提供，随机分配及指标真实性须按原始记录核验。

检查页同时给出案例、商品、素材版本、多方案可配对组、随机分配字段覆盖和逐行计数摘要。导入后可用 `/api/business-data/imports/{sha256}/quality` 重取同一质量摘要。计数合计未按重叠统计窗口去重，不能当作总体 CTR 或 CVR。

扩展结果列按原值保存到规范化记录；填写 `gmv`、`refund_amount` 或 `total_cost` 时须同时填写三字母 `currency_code`（例如 `CNY`）。`total_cost` 是归属于该方案和统计窗口的商品、履约、平台、营销等总成本，不重复包含退款。检查页显示各列有值行数，仅在全行有值时合计；多币种批次不合并金额。扩展结果列不进入事前预测输入或当前支付率模型特征。预测结果回流时，报告另按行复算 CTR、加购率、支付率、GMV／支付订单、GMV／分配用户及 GMV 减退款额；三项金额齐全时另算贡献利润 `gmv - refund_amount - total_cost`。这些是用户提供计数和金额的描述性指标，尚未形成收益预测或商业验收指标。

明确标记对照／处理方案且两组都有分配人数时，回流报告另以分配用户为分母复算支付率、订单及金额差值，见[分配口径虚构样例](examples/business-assigned-outcome-example.csv)和[验证口径](reports/分配用户口径对照结果验证.md)。这组计算与独立访客条件支付率预测分开呈现；只有原始随机分组及结果记录得到核验后才能用于因果判断。

两组同币种、同统计口径且均填写 GMV、退款额和总成本时，还可计算每分配用户贡献利润差值。含成本的[虚构样例](examples/business-assigned-cost-outcome-example.csv)和[验证记录](reports/成本与贡献利润回流验证.md)给出完整口径；结果仍是用户提供数据的描述性比较。

结果回流包可另上传脱敏的原始分配日志 CSV，核对唯一单位、跨方案重复、分组人数与统计开始日期。必填列为 `campaign_id,experiment_id,sku_id,variant_id,assignment_unit,unit_id,assigned_at`，可选 `audience_id,segment_id`；`unit_id` 是同一实验内稳定的脱敏单位标识，`assigned_at` 为带时区的 ISO 时间。当前按单一统计窗口核验每个结果分组；同一分组有多个窗口须先整理为一个口径。页面与 `POST /api/business-reconciliations/{id}/assignment-audit` 接受日志并生成 `assignment-audit.zip`，包含原始 CSV 和可复算 JSON；每次读取回流包均重新核对。人数吻合仅说明提供的两份文件内部一致，不验证日志完整性、随机分配算法或原始支付事件。详见[原始分配日志核验验证](reports/原始分配日志核验验证.md)。

导入后可在同页按批次下载 `/api/business-data/imports/{sha256}/prediction-inputs.csv`（事前商品、营销素材及投放条件）与 `/api/business-data/imports/{sha256}/aggregate-labels.csv`（独立支付计数）。两份文件使用相同的稳定 `id`，由事前字段生成；结果计数变动不会改变 ID，素材、分群或统计窗口变动会改变 ID。空 `segment_id` 沿用旧版稳定 ID 和预测文件格式的读取规则；非空分群使用新版 ID，预测与结果必须填写同一分群。`unique_visitors=0` 的行同时从两份文件排除，响应头 `X-Skipped-Zero-Visitor-Rows` 给出数量。导出前应按数据提供方的权限管理原始业务信息。

对预测输入逐行生成并冻结 `id,probability` CSV，可选 `baseline_probability` 及成对的 `lower_probability,upper_probability` 列。页面会从所选批次读取分离标签并上传两份原始文件；也可调用 `POST /api/evaluations/aggregate-conversion/run`（multipart 字段 `predictions`、`labels`），或运行 `python -m marketbench.aggregate_evaluation predictions.csv aggregate-labels.csv --output data\evaluations\aggregate-conversion.json`。评测要求 ID 完全一致、唯一，`0 <= paid_users <= unique_visitors` 且 `unique_visitors > 0`。输出逐访客 Log Loss、Brier、10 桶 ECE、案例宏平均误差；提供基线时计算 Log Loss 差值及以案例为单位的配对 Bootstrap 区间；提供区间时另复算聚合行观测支付率覆盖率和平均宽度。报告及原始两文件保存在本地 SQLite，可经 `/api/evaluations/{id}` 读取。该工具只复算计数对应的预测指标；预测冻结时间、访客去重、窗口重叠和数据来源仍需按原始记录核验。确定性样例与口径见[业务聚合转化独立复算验证](reports/业务聚合转化独立复算验证.md)。

导入批次已有足够独立样本时，可在“业务模型中心”选原始实验、新 SKU 或时间留出，按需启用 Platt/Isotonic 校准、聚合支付率区间或上传 AI 特征 CSV，再点击“训练并评测”。服务将模型、所用 AI 特征原文件及分离测试文件保存在数据库同目录下的 `business-models/<模型 ID>`，页面列出各候选模型的留出 Log Loss、Brier、ECE、案例误差和可选区间覆盖率；这些指标由独立复算器对冻结文件计算。可下载训练清单、模型、特征、预测和标签。对应 API 为 `POST /api/business-models/train`、`GET /api/business-models`、`GET /api/business-models/{模型 ID}` 及文件下载接口。仅从真实数据导入批次训练并经独立验证后，才能判断目标业务预测能力；当前样例测试保持 `exploratory`。页面和 API 的隔离验证见[业务模型中心验证](reports/业务模型中心验证.md)。

也可从项目根目录运行以下离线基线流程；`--output` 指向 J 盘上的新空目录：

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.venv\Scripts\python.exe -m marketbench.business_training <导入批次 SHA-256> --split sku --output data\business-models\sku-holdout-001
.venv\Scripts\python.exe -m marketbench.aggregate_evaluation data\business-models\sku-holdout-001\logistic-predictions.csv data\business-models\sku-holdout-001\test-labels.csv --output data\business-models\sku-holdout-001\logistic-evaluation.json
```

`--split` 也可选 `experiment` 或 `time`。输出包含 `manifest.json`、`models.joblib`、四种基线预测和独立测试标签；只在训练分区拟合模型，留出数据不参与调参。现在仅以虚构样例验证流程；划分规则、特征和样例复算见[业务聚合基线训练与隔离留出验证](reports/业务聚合基线训练与隔离留出验证.md)。

需要比较概率校准时，追加 `--calibration both`。流程会从训练侧按同一分组方式再划出校准集，用成功／失败计数拟合 Platt，并用访客权重拟合 Isotonic；另导出 `logistic_platt`、`logistic_isotonic`、`catboost_platt`、`catboost_isotonic` 四份测试预测。清单分别记录拟合集、校准集和测试集 ID。校准分区须同时有支付与未支付访客；正式选择方法只能依据开发或校准数据，不能依据冻结测试结果回选。

需要聚合行观测支付率的预测区间时，追加 `--prediction-interval-alpha 0.1`（名义覆盖率 90%）。流程在训练侧另外隔离区间校准组，以每组最大的绝对支付率残差确定有限样本分位半径，导出区间上下界。点概率校准组与区间校准组分离；组数不足以产生有限分位时区间为 `[0,1]`。独立复算器报告冻结测试集的实际行覆盖率、按案例／实验／SKU 的整组覆盖率及平均宽度；实验与 SKU 指标使用分离标签中的对应标识。分组可交换是区间覆盖解释的条件；时间留出仅作经验检验。样例与完整口径见[业务聚合支付率预测区间验证](reports/业务聚合支付率预测区间验证.md)。

对尚无结果计数的新方案，可将事前字段填入[两方案示例 CSV](examples/business-prediction-input-example.csv)，用已训练的业务模型离线生成预测：

已有消费者模拟实验时，可在实验结果页上传同一份事前方案 CSV，下载与各方案配对的 SSR 五级特征文件，再到“业务预测”页与该 CSV 一起上传。商品标题、描述、方案文案、实际到手价及权益须与模拟输入逐项一致，每个方案一行；权益按“优惠规则；服务权益”组合。特征文件带模拟实验 ID、来源哈希和生成时间，可在业务模型训练及预测清单中追溯。统计开始日须晚于特征生成日期；使用增强模型还须匹配训练时的特征版本与模型 ID。工程验证见[模拟 SSR 特征与事前预测输入关联验证](reports/模拟SSR特征与事前预测输入关联验证.md)。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.venv\Scripts\python.exe -m marketbench.business_predict examples\business-prediction-input-example.csv --model-dir data\business-models\sku-holdout-001 --model logistic --output data\forecasts\proposal-001
```

输入可带已导出的稳定 `id`，也可不带；工具验证事前字段，拒绝结果计数，生成 `normalized-inputs.csv` 的稳定 ID。新空输出目录保存原始输入、规范化输入、`predictions.csv`、预测时间与模型／输入哈希清单 `forecast.json`，以及可供外部登记的 `forecast.sha256`。若训练模型包含概率校准或支付率区间，可用相应模型名生成；模型名须事先选定，不能用正式测试结果回选。已训练的 `logistic_plus_<AI 特征族>` 也可事前推理，追加对应 `--feature-file <CSV>`；组合模型须同时提供内容向量和 SSR 文件。[虚构事前 SSR 示例](examples/business-prospective-ssr-example.csv)展示 ID、原始输入文件 SHA-256、带时区的特征可用时间及五级分布。特征族、列、版本、模型 ID 必须与训练清单一致，所有特征须早于各行统计开始日期。无 ID 的原始输入可先运行基础模型得到稳定 ID，再生成 AI 特征文件；增强预测应使用同一原始输入字节。统计开始日期晚于本机预测日期时输出状态为 `exploratory_local_lock`；同日或历史输入分别标为 `same_day_timing_unverified`、`retrospective_replay`。本地时间与哈希仍须结合独立上线记录核验，目标业务模型尚待真实数据验证。完整契约见[事前业务推理与预测冻结验证](reports/事前业务推理与预测冻结验证.md)。

已按上文命令冻结预注册协议时，可给预测命令加 `--preregistration data\protocols\<实验 ID>.json`，或在工作台选择该 JSON。文件中 `experiment_id` 须与本次预测全部输入行一致。预测和回流包均保存原文件及摘要，下载后可复核；本机冻结时间仍须与外部实验登记及实际上线时间核对。隔离验证见[预注册记录与预测包关联验证](reports/预注册记录与预测包关联验证.md)。

取得同批方案的实际计数后，将含结果列的业务 CSV／XLSX／JSON／Parquet 交给回流命令：

```powershell
.venv\Scripts\python.exe -m marketbench.business_reconcile data\forecasts\proposal-001 data\incoming\proposal-001-outcomes.csv --output data\evaluations\proposal-001
```

命令先核对冻结包各文件哈希，AI 增强预测还核对原特征文件的来源、版本、模型 ID 和哈希；随后按稳定 ID 要求预测与结果完整一一配对，独立复算点概率与可选区间指标。对商品、人群、渠道、统计窗口及来源一致的多方案组，还报告模型首选与观察最高支付率是否一致、观察决策损失；单方案、重复方案或预测并列的组不参与比较。结果文件可选填 `treatment_assignment`，每行取 `control` 或 `treatment`。同口径组全部标记、恰有一个对照方案且至少有一个处理方案时，报告逐对计算预测与观测支付率差值及绝对误差；缺标记的组不计算。该标记不参与事前稳定 ID，随机分组和访客去重仍需原始记录核验，差值不能解释为因果 Lift。新空目录保留预测包及所用 AI 特征、原始结果文件、生成的聚合标签及 `evaluation.json`，可从其中两份 CSV 再次独立复算。详见[对照方案支付率差值验证](reports/对照方案支付率差值验证.md)和[冻结预测与结果回流验证](reports/冻结预测与结果回流验证.md)。

同划分比较 AI 特征时，添加一个或多个 `--feature-file <CSV>`。每份文件包含 `id,source_sha256,feature_family,feature_version,model_id,feature_available_at`，以及所选特征族的数值列：`content_embedding_000` 等、`llm_score`、`direct_intent_score` 或 `ssr_p1`～`ssr_p5`。示例格式见[虚构 SSR 文件](examples/business-ai-ssr-example.csv)；其两行不足以训练留出模型。特征须覆盖所选导入批次全部非零访客行，且声明的生成日期早于统计开始日期。流程在基础 Logistic 之外导出 `logistic_plus_<特征族>-predictions.csv`；同时提供内容向量与 SSR 时还导出两族组合。所有对照使用同一划分和训练权重，来源文件哈希及版本写入清单。文件内时间和来源仍需用原始调用日志核验；具体规则见[业务 AI 特征同划分对照入口验证](reports/业务AI特征同划分对照入口验证.md)。

工作台的“预测与回流”页提供同一链路：选择“业务模型中心”保存的模型和预测方法，上传事前方案 CSV、增强模型所需的 AI 特征 CSV 及可选的冻结预注册 JSON，生成预测包并查看前 20 行概率；后续上传对应业务结果，查看独立复算指标、同口径方案排序和有明确对照标记时的支付率差值。预测与回流历史可刷新重读，原始输入、特征、预注册记录、预测、哈希清单、原始结果、聚合标签和报告均可下载。页面的事前字段模板由 `/api/business-forecasts/example-input.csv` 提供。API 分别为 `POST/GET /api/business-forecasts`、`GET /api/business-forecasts/{id}`、`POST /api/business-forecasts/{id}/reconciliations`、`GET /api/business-reconciliations` 与 `GET /api/business-reconciliations/{id}`；文件位于对应的 `/files/{filename}`。上传字段：预测为 `model_id`、`model_name`、`file`、可重复的 `feature_files`、可选的 `preregistration`；回流为 `file`。本机数据目录由 `MARKETBENCH_DB` 的父目录决定，预测包与回流包分别在 `business-forecasts/`、`business-reconciliations/`。隔离虚构样例的 API、浏览器操作与历史重读见[预测与回流工作台验证](reports/预测与回流工作台验证.md)。

回流报告核验后可点击“保存回流结果到业务数据中心”，把同一原始文件作为新批次登记；按源文件 SHA-256 去重，之后可从业务模型中心选择该批次训练新模型版本。`POST /api/business-reconciliations/{id}/import` 执行这一操作，`GET /api/business-reconciliations/{id}` 返回导入状态。旧版回流包若没有 `evaluation.sha256`，系统仍对预测、原始结果、聚合标签及报告的可计算字段独立复算，并明确标记为旧包；新包同时核对报告哈希。两类凭证不混同。

若回流包包含上线前冻结的 AI 特征，下一版模型训练可选择该回流包并上传其中的 `features-<族>.csv` 原文件。业务模型中心将 `reconciliation_id` 与训练请求一起提交，校验结果批次哈希、逐行稳定 ID、特征生成时间和原文件字节；特征中的 `source_sha256` 保持原预测输入哈希，训练清单另存结果批次哈希、回流包 ID 和预测清单哈希。由此可追溯特征在结果出现前已固定。直接提交不同来源或改动后的特征会被拒绝。该流程仍需独立验证真实来源和模型增量，详见[回流特征再训练验证](reports/回流特征再训练验证.md)。

多次已冻结的 SSR 预测及结果回流可组装为一个训练批次，命令中的 ID 从“预测与回流”历史页获取：

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.venv\Scripts\python.exe -m marketbench.business_assembly <回流包 ID 1> <回流包 ID 2> --output data\business-assemblies\batch-001
```

命令重读每个回流包及冻结 SSR 特征，要求特征版本、模型和列一致，检查合并后的业务行与稳定 ID 不重复。新目录保存可在“业务数据导入”页上传的 `business-data.json`、随后在“业务模型中心”上传的 `features-ssr.csv`，以及列出各回流包和原文件 SHA-256 的 `manifest.json`。特征文件的来源哈希会重算为合并业务文件的哈希；原始特征文件仍留在各回流包内。可运行以下命令对来源及输出重新核验：

```powershell
.venv\Scripts\python.exe -c "from pathlib import Path; from marketbench.business_assembly import verify; print(verify(Path('data/business-assemblies/batch-001')))"
```

隔离八次虚构实验、16 行组装与再训练结果见[多次冻结回流联合样本组装验证](reports/多次冻结回流联合样本组装验证.md)。

“预测与回流”页也可勾选多条回流记录，点击“组装并导入”。页面保存组装包、自动登记业务批次，并提供合并业务数据、SSR 特征和来源清单下载。之后到“业务模型中心”选择该批次并上传下载的 `features-ssr.csv`。对应 API 为 `POST/GET /api/business-assemblies`、`GET /api/business-assemblies/{id}` 和 `/files/{filename}`；创建请求体是回流包 UUID 数组。

## 商品图片解析

“商品图片解析”接受 PNG、JPEG 和 WebP 主图、海报或页面截图，使用支持图片输入的 OpenAI-compatible 聊天模型提取商品名、规格、价格、优惠、服务及视觉层级。每一项附带模型给出的图片文字或区域描述，并标明可见文字或视觉推断；输出状态为“模型生成，待人工核验”。接口不自行计算优惠，也不把图片上的优惠声称当作已核验到手价。

解析结果保存原图 SHA-256、原始图片字节、模型原始响应、模型 ID 和提示版本。`POST /api/materials/images` 使用 multipart 字段 `file`、`base_url`、`model`、可选 `api_key`；`GET /api/materials/images` 列出最近 50 次解析，`GET /api/materials/images/{id}` 查询结果，`GET /api/materials/images/{id}/raw` 下载原图。上传密钥只用于当次调用，不写入记录。合成海报的真实模型与页面检查见[图片解析验证](reports/商品图片解析验证.md)。

## 优惠试算

“优惠试算”把已核实的规则录成结构化输入，再计算到手价。支持立减、满减、比例折扣、优惠券、补贴及封顶、套购、以旧换新，以及配送、安装、拆旧等服务费。每条规则保留原文、资格和可选互斥组；按输入顺序检查门槛并作用于当前商品小计，最后加入服务费。资格未确认时不输出确定价格。试算价用于方案实验前，需同步核对商品条件和各方案文案。

`POST /api/promotions/quote` 的金额以元为单位，比例 `rate=0.10` 表示减免 10%；返回金额为两位小数字符串。计算、接口和页面验证见[优惠试算验证](reports/优惠试算验证.md)。

## 人群权重校准

“人群权重”接受有来源说明的边际比例配置，并以迭代比例拟合（IPF）调整当前消费者面板的权重。[JSON 示例](examples/audience-margins-example.json)只演示输入格式，不代表真实人群。`margins.segment` 使用面板的人群名称；其他分类字段可在 `attributes_by_persona` 中按消费者 ID 补充。每个字段的目标类别须与面板实际类别完全一致，各类别比例为正且合计为 1；面板缺少必要的属性组合时接口返回不相容错误。

页面先显示新权重、最大边际误差和有效样本量；点击“应用到方案实验”后才改变面板。应用后的来源、适用范围、目标边际和算法版本随实验输入保存，属性随消费者画像进入模型提示。手动改动面板会撤销校准记录。来源和比例由用户提供，系统只验证数学匹配，不赋予真实人群代表性。接口为 `POST /api/audiences/calibrate`；计算、接口和页面检查见[人群边际校准验证](reports/人群边际校准验证.md)。

同页可选择 1～40 人，按当前面板权重有放回抽样。预览列出每次抽中的来源画像；应用后，每个抽样位置作为独立模拟消费者，权重为 `1/抽样人数`。原面板、原权重、来源哈希、抽样种子和抽中位置随实验保存；改动抽样后的画像会撤销抽样记录。该抽样只代表所提供的面板及其权重，未校准的示例画像不因此成为真实目标人群。接口为 `POST /api/audiences/sample`，见[面板随机抽样验证](reports/消费者面板随机抽样验证.md)。

## 验证

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m pytest backend\tests -q
cd frontend
npm run build
```

当前 SSR 中文锚点属于待验证版本。后续需用真实中文消费者回答、商品刺激和对应 Likert 标签确认测量有效性，并使用真实营销结果确认排序与转化预测能力。路线及验收标准见 [PLAN.md](PLAN.md)。

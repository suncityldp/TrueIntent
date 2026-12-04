# TrueIntent（真意）

![TrueIntent 头图。同一组模拟顾客面对两版空调方案，琥珀色与青绿色光线勾勒各自的购买意向。](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>AI 消费者模拟、中文 SSR 诊断与转化校准工作台 · 源码公开，限非商业使用</strong><br/>
  <sub>Web 工作台 · 13 项全链路 MCP Server · Agent Skill / Plugin · Chrome 侧边栏扩展 · Docker 一键部署</sub>
</p>

<p align="center">
  <strong>简体中文</strong> | <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 13" src="https://img.shields.io/badge/MCP%20Tools-13-orange.svg" />
</p>

**TrueIntent（真意）** 面向营销方案对比、AI 消费者模拟（Semantic-Similarity Rating, SSR）与真实业务转化校准，致力于把**工程实现、方法有效性与商业有效性严格分层**——既支持低门槛离线/云端对比与挑刺改写，也提供可独立复算、防数据泄漏、全链路 SHA-256 存证的业务校准引擎与公开基准。

> **科学诚实声明**：未经真实历史成交校准的 AI 消费者模拟仅用于**探索性初筛与购买阻力诊断**，不能直接等同于真实 CTR、支付 CVR 或因果增量。系统强制展示**模拟有效样本量（ESS）**与模拟噪声区间，所有公开基准与合成演示均清晰标注适用边界。

---

## 为什么选择 TrueIntent？

| 能力维度 | 典型纯模拟库 / Skill（如 `TinyTroupe` / `EDSL` / `PyMC SSR`） | **TrueIntent（真意）** |
| :--- | :--- | :--- |
| **核心阶段** | 上半场：AI 扮演用户填问卷 / 开焦点小组 | **上半场 + 下半场**：模拟挑刺 + **真实历史数据校准与利润回流** |
| **中文 SSR 工程排雷** | 以英文语境为主，易踩英文向量中文极性塌缩暗坑 | 内置极性余弦与序单调率审计、7 套中文场景锚点包、温度自动寻优；**支持免向量 Direct Likert 自动降级** |
| **防 AI 瞎编与偏见** | 主要靠提示词约束，单模型输出 | **程序化事实核查改写** + **跨厂商/跨接口多模型评委团共识预警** + **画像逻辑体检** |
| **不确定性与防作弊** | 较少报告有效信息量与事前存证 | **模拟有效样本量（ESS，保守先验 + 按独立实验探索性估计 ρ）** + **SHA-256 事前锁档与独立复算** |
| **使用形态** | 多为纯 Python 代码库 | **Web 工作台 + Docker + 13 工具零依赖 MCP/Skill 插件 + Chrome 侧边栏扩展** |

---

## 核心架构与四大工作区

```mermaid
flowchart LR
  A["1. 方案对比<br/>多场景锚点 / 行业画像生成与体检<br/>VLM 读图 / 优惠试算 / 阻力改写"] --> B["模拟与稳健引擎<br/>请求级哈希缓存 / 免向量 Direct 降级<br/>跨端点多模型评委团 / ESS 动态标定"]
  B --> C["2. 历史记录<br/>断点续跑 / 零调用重放<br/>犹豫顾客 What-if 追问 / SHA-256 锁档"]
  C -->|"导出事前 SSR 特征"| D["3. 业务建模<br/>分组防泄漏留出 / CatBoost+AI 特征消融<br/>Platt·Isotonic 校准 / 预测冻结 / 利润回流"]
  E["4. 基准与诊断<br/>9 项公开数据集基准<br/>中文 SSR 根因审计"] --> D
  F["轻入口生态<br/>13 工具 MCP Server / Agent Skill<br/>Chrome 侧边栏扩展"] --> B
  F --> D
```

1. **方案对比**：内置 3 套家电预设、4 套人群模板（含 **24 人中国家电标准分层面板**，上限 100 人），支持**一键生成跨行业分层画像**（宠物/SaaS/内容/招聘/通用电商）、**画像逻辑体检**、可视化 IPF 权重校准、**7 套可插拔中文场景锚点包**（电商/内容点击/SaaS 试用/活动报名/简历筛选）、**免向量 Direct Likert 自动降级**、**请求级内容哈希缓存**、**跨接口/跨厂商多模型评委团**、**多模态 VLM 直读方案海报图**、**模拟有效样本量（ESS，支持历史回流动态标定 $\rho$）**、结构化优惠试算、事实核查改写与**定向追问犹豫顾客（What-if）**。
2. **历史记录**：逐条持久化长任务（1～8 并发、取消、断点续跑、失败项定向重跑、零新增调用重放）、预测快照 SHA-256 锁定、真实结果回流与修订历史。
3. **业务建模**：支持 CSV/XLSX/JSON/Parquet 校验导入、按实验 / 新 SKU / 时间严格分组留出、**Logistic & CatBoost + AI 特征（内容向量 / SSR / Direct 评分）**同划分消融、SSR 温度自动寻优、独立分区 Platt/Isotonic 校准、有限样本预测区间、事前预测包冻结、结果回流独立复算（含 GMV / 退款 / 贡献利润 / 脱敏分配日志核验）与预注册自动判定（`PASS / FAIL / INCONCLUSIVE / BLOCKED`）。
4. **基准与诊断**：注册 9 项公开基准与中文 SSR 根因诊断面板，所有预测与标签分离存证并独立复算。

---

## 一、完整项目部署与使用（Web 工作台）

### 环境要求
- 任意兼容 OpenAI `/v1/chat/completions` 的模型服务（本地 LM Studio / Ollama / llama.cpp，或 DeepSeek / OpenAI / 硅基流动等云端 API）
- **免本地向量模型模式**：若未部署向量模型，将 Embedding 留空（或选 `direct_likert`）即可自动使用结构化 1～5 级 Direct Likert 打分，**零本地向量依赖**即可完整体验对比、ESS 与 What-if 追问；
- **高精度中文 SSR 模式（可选）**：强烈推荐使用 **`text-embedding-bge-m3`**（无需前缀）或 `Qwen3-Embedding`；避免使用英文偏置向量（如 `nomic-embed-text-v1.5`，会导致中文 SSR 极性塌缩）。

### 方式 1A：Docker 一键部署（最省心，免装 Python 与 Node）

```bash
git clone https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
docker compose up --build
```

启动后浏览器访问 `http://127.0.0.1:8000`（容器内已配置 `host.docker.internal`，若模型跑在宿主机 LM Studio/Ollama，在网页接口地址填 `http://host.docker.internal:1234/v1` 即可直连；所有本地数据持久化在 `./data` 目录）。

### 方式 1B：本地源码部署

**Windows PowerShell：**

```powershell
# 1. 创建虚拟环境并安装后端依赖（Python >= 3.11）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2. 构建前端（Node.js >= 20）
cd frontend
npm install
npm run build
cd ..

# 3. 一键启动本地服务（默认监听 http://127.0.0.1:8000）
powershell -ExecutionPolicy Bypass -File scripts\start-trueintent.ps1
```

**Linux / macOS：**

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install && npm run build)
PYTHONPATH=backend uvicorn trueintent.api:app --host 127.0.0.1 --port 8000
```

### 快速上手（Web 工作台）

打开工作台后点 **打开示例**，无需模型或 API Key 就能查看已保存的空调价格对比。商业试用或使用请联系 [商业授权](mailto:suncityldp@icloud.com)。

1. **连接模型**：打开 `http://127.0.0.1:8000`，点击右上角 **「模型连接 → 一键探测本机」**（自动探测 `1234 / 1235 / 11434 / 8080`），或手动填写云端 OpenAI 兼容地址与聊天模型（API Key 仅当次内存使用，绝不落库）。
2. **生成与体检人群**：在「目标消费者面板」点击 **「一键生成行业画像」**（支持零 API 离线分层模板或 AI 定制），点 **「画像逻辑体检」** 排除预算矛盾与重复画像。
3. **运行对比与追问**：填写方案 A/B（可选挂载方案海报图开启 VLM 视觉评测，或在高级参数开启跨接口多模型评委团），运行后查看模拟有效样本量（ESS）与购买障碍，切到 **「追问犹豫顾客」** 验证补充承诺是否奏效。
4. **业务建模示例**：在「业务建模」下载配套的[训练数据](examples/open-source-synthetic-business-demo.csv)、[事前输入](examples/synthetic-business-demo-prediction.csv)和[模拟回流结果](examples/synthetic-business-demo-outcomes.csv)。按实验分组训练，选 Logistic 后冻结补充样表的预测，再上传回流表独立复算。三份表均为合成演示，日期用于历史回放。

---

## 二、AI Agent Skill 与 MCP 智能体插件部署与使用

TrueIntent 内置**零额外依赖**的纯标准库 JSON-RPC 2.0 MCP stdio 服务（`backend/trueintent/mcp_server.py`），并将 **MCP 工具 + 科学诚实红线规则 + 5 步实验 SOP** 打包成了标准插件与 Skill，适合在 **Claude Code、Cursor、Antigravity、Cherry Studio** 等 AI 客户端中直接用自然语言调度。

### 1. 前置准备
先按上方「本地源码部署」第 1 步安装好 Python 依赖（仅需后端依赖，**无需构建前端、无需启动 8000 端口服务**）。

### 2. 三种接入方式

* **方式 A：直接加载官方插件全家桶（支持 Antigravity / Claude Code 插件体系）**
  * 仓库已自带完整插件目录：[`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json)（内含 `plugin.json`、`mcp_config.json`、科学红线 `rules/AGENTS.md` 与 `skills/trueintent/SKILL.md`），克隆仓库后在工作区内打开即自动发现。
* **方式 B：独立挂载 Skill（仅需 SOP 指导书时）**
  * 将 [`.agents/skills/trueintent/SKILL.md`](.agents/skills/trueintent/SKILL.md) 复制到你的项目 `.agents/skills/trueintent/` 或全局 Skills 目录即可。
* **方式 C：通用 MCP 客户端手动配置（Cursor / Claude Desktop / Cherry Studio / Windsurf）**
  * 在客户端的 `mcp_config.json` / `claude_desktop_config.json` 中加入（把 `/path/to/TrueIntent` 换成你的本机仓库路径，Windows 可指向 `.venv\Scripts\python.exe`）：

```json
{
  "mcpServers": {
    "trueintent": {
      "command": "/path/to/TrueIntent/.venv/bin/python",
      "args": ["-m", "trueintent.mcp_server"],
      "cwd": "/path/to/TrueIntent",
      "env": {
        "PYTHONPATH": "backend"
      }
    }
  }
}
```

### 3. 已暴露的 13 项全链路 MCP 工具

| 类别 | 工具名 | 作用 |
| :--- | :--- | :--- |
| **场景与画像** | `trueintent_list_anchor_packs` | 列出 7 套中文场景 SSR 锚点包（电商/内容/SaaS/活动/简历） |
| | `trueintent_generate_personas` | 按任意业务场景与价格一键生成分层画像（离线秒出 / LLM 定制） |
| | `trueintent_validate_personas` | 对画像面板做逻辑体检（矛盾/重复/多样性/权重集中度） |
| **模拟与追问** | `trueintent_compare_offers` | 运行多方案对比（支持缓存、免向量 Direct 降级、VLM 读图、跨接口评委团、ESS） |
| | `trueintent_followup_hesitant` | 对已保存实验中最犹豫的画像发起 1 轮假设追问（What-if） |
| | `trueintent_cache_status` | 查看或清空 SQLite 模型请求级内容哈希缓存 |
| | `trueintent_uncertainty_calibration` | 查看 ESS 的模型相关性 $\rho$ 标定状态（保守默认 vs 历史回流实证标定） |
| | `trueintent_optimize_ssr_temperature` | 基于验证集真人分布或得分网格寻优 SSR 温度参数 |
| **业务建模闭环** | `trueintent_import_business_data` | 校验并导入历史转化 CSV/XLSX/JSON/Parquet，输出质量报告与 SHA-256 |
| | `trueintent_list_business_imports` | 列出已导入的业务数据批次 |
| | `trueintent_train_business_model` | 分组防泄漏训练 Logistic / CatBoost + AI 特征消融 + Platt/Isotonic 校准 |
| | `trueintent_freeze_business_forecast` | 对新方案生成预测并打包 SHA-256 事前冻结凭证 |
| | `trueintent_reconcile_business_forecast` | 回流真实投放结果，独立复算指标、GMV/退款/贡献利润与自动判定 |

### 4. 对话使用示例
挂载成功后，可以直接对 AI 助手说：
> *“帮我用 TrueIntent 给一款 199 元无谷猫粮生成 12 个分层画像并做体检，然后用免向量 Direct 模式对比这两版详情页文案，顺便对最犹豫的 5 个人追问：如果送 200g 试吃装不吃包退，他们会不会下单？”*
>
> *“把 `examples/open-source-synthetic-business-demo.csv` 导入 TrueIntent，按 experiment 分组训练并做概率校准，把结果和留出 Log Loss / ECE 汇总给我。”*

---

## 三、Chrome / Edge 浏览器侧边栏扩展部署与使用

适合在逛商品详情页、小红书/公众号创作后台或招聘网站时，**免复制粘贴、现场抓取网页文案**跑快速对比：

1. 先启动 TrueIntent 后端服务（Docker `docker compose up` 或本地 `start-trueintent.ps1`，默认监听 `http://127.0.0.1:8000`）；
2. 在 Chrome 或 Edge 地址栏打开 `chrome://extensions`（或 `edge://extensions`），开启右上角 **开发者模式**；
3. 点击 **「加载已解压的扩展程序」**，选择仓库内的 [`extensions/chrome-sidebar`](extensions/chrome-sidebar) 目录；
4. 点击浏览器工具栏上的 TrueIntent 图标呼出侧边栏 $\rightarrow$ 点 **「探测本地模型」**（向量模型可留空自动走免向量 Direct 模式）$\rightarrow$ 点 **「一键抓取当前页面」** $\rightarrow$ 微调方案 B 后直接运行 6 人分层挑刺与犹豫顾客 What-if 追问。

> 详细说明见 [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md)。

---

## 公开数据实证

下表汇总本项目在公开数据集与本机可控环境下的全部可复现实验，详细方法、源文件哈希与完整指标见 [`docs/experiment-results.md`](docs/experiment-results.md) 与 `reports/`：

**v0.4.1 独立复测**使用此前对照之外的 60 组 Upworthy 标题实验。Direct 和 SSR 的 Log Loss 点估计均优于结构化基线，按实验重抽样的 95% 区间均跨零。同模型六轮中文 A/A 中，6、12、24 画像的平均绝对分差分别为 0.105、0.131、0.100 分。 [复测报告](reports/release-041-validation.md)

| 评测维度 | 数据集 / 任务 | 核心实证结果 | 科学结论与边界 | 报告 |
| :--- | :--- | :--- | :--- | :--- |
| **开源案例：A/B 业务建模 + AI 特征消融** | **Upworthy Research Archive**（120 组随机 A/B、405 行、937,287 曝光） | `catboost_plus_ssr_platt` 留出 Log Loss **0.063455** / ECE **0.00102**（未校准 CatBoost ECE 0.03300 → 降 **32×**）；30 组留出回流首选命中 40.0%、70 对差值 MAE 0.371pp | 概率校准改善最大。SSR 的小幅差值及首选命中率来自同一留出集上的探索性选模，任务标签为点击 | [报告](reports/开源案例-Upworthy真实AB文案AI特征消融.md) |
| **开源案例：真人 5 级意向分布 & 40 商品定价** | **Twin-2K-500**（6 项 5 级调查 4,410 标签 + 40 款带价商品 N=2,058/款） | 5 级分布：`BGE-M3 SSR` KS **0.8378** / Wasserstein **0.3647**（优于 Direct Likert 0.7802 / 0.4270 与均匀基线 0.7258）；40 商品跨品类零样本：`ρ ≈ -0.10`（真人重测 `+0.735`） | 公开复现 SSR 的分布平滑优势，同时直接证明**未校准模拟不能替代真实业务转化数据** | [报告](reports/开源案例-Twin2K500真人五级意向分布复现.md) |
| **中文 SSR 根因诊断与向量横评** | 4 份历史控制日志（180 向量）+ 60 条 9 类中文家电压测语料 | `nomic-embed-text-v1.5` 中文极性塌缩（`cos(L1,L5)=0.9468`，单调率 29.2%）；换用 **`bge-m3`** 后 `cos=0.5758`、0 预警、5/5 对比组通过，历史虚假补贴与价格控制全部翻正 | 定位中文 SSR 失真工程根因；`Direct Likert` 对“夸文案无需求/反讽”仍明显更准（ρ=0.940 vs 0.808），建议两族特征并用 | [根因](reports/SSR-中文测量失真根因诊断.md) / [横评](reports/中文向量模型-SSR压测横评.md) |
| **中文跨预算价格控制 & 24 人大面板 A/A** | `qwen3.8-27b` + `bge-m3`（`zh-v0.2`，4 并发） | 跨预算降价（2999→2399）**3/3 轮正向**（均值 `+0.321`，预算敏感画像 `+0.862`）；24 人 A/A（48 次调用，4.9 分钟）噪声 `|B-A|` 由 3 人基线 `0.186` 降至 **`0.0122`**（SE=0.0683，动作一致 87.5%） | 工程控制全部通过；子群（4 人）仍有波动，大面板适用于整体方案初筛 | [报告](reports/BGE-M3中文控制与大面板实测报告.md) |
| **电子家电事件转化 & 新 SKU 泛化** | **REES46 电子家电事件**（676,640 首次浏览，时间留出 262,243） | 品类/品牌/价格 Logistic Log Loss `0.16619 → 0.16003`；7,180 款未见 SKU 改善 `0.00228` | 验证结构化基线与新 SKU 诊断；无营销文案与支付凭证 | [报告](reports/REES46-电子家电事件转化基线.md) |
| **随机实验因果增量（RCT）** | **Hillstrom 邮件 RCT**（64,000 人三组随机实验） | 男装/女装邮件相对对照购买率 `+0.681pp / +0.311pp`，人均消费 `+$0.77 / +$0.42`；二元策略 IPW 独立复算验证通过 | 验证因果增量与策略价值复算器；缺邮件原文与商品价格 | [报告](reports/Hillstrom-首轮评测.md) |
| **其他公开行为/会话/零售基准** | **UCI**（12,330 会话）、**OPeRA**（5,856 动作）、**84.51° completejourney**（147 万交易） | 全部提供冻结哈希、独立留出基线与可复算产物 | 覆盖会话转化、下一步动作、观察性用券复购 | [索引](docs/experiment-results.md) |

---

## 常用 CLI 工具

先激活虚拟环境并设置 `PYTHONPATH=backend`：

```powershell
# 1. 下载并核验公开数据集（按冻结 SHA-256 校验，仅存本地 data/）
python -m trueintent.download uci
python -m trueintent.download upworthy
python -m trueintent.download hillstrom
python -m trueintent.download twin-persona
python -m trueintent.download opera-behavior
python -m trueintent.download rees46-electronics

# 2. 中文 SSR 向量模型压测与 Direct vs SSR 对比
python -m trueintent.ssr_diagnostics audit-controls --output reports/ssr-root-cause-audit.json
python -m trueintent.ssr_diagnostics benchmark-embedding --base-url http://127.0.0.1:1235/v1 --embedding-model text-embedding-bge-m3 --anchor-version zh-v0.2 --output reports/my-embed.json
python -m trueintent.ssr_diagnostics compare-direct-vs-ssr --base-url http://127.0.0.1:1235/v1 --chat-model qwen3.8-27b-gsq-rco --embedding-model text-embedding-bge-m3 --output reports/my-direct-vs-ssr.json

# 3. 复现两大公开标杆案例
python scripts/evaluate_upworthy_business_ablation.py
python scripts/evaluate_twin_intent_distribution.py

# 4. 独立评测复算器（二分类 / 业务聚合 / 排序 / 五级意向 / 因果策略）
python -m trueintent.evaluation predictions.csv labels.csv --output eval.json
python -m trueintent.aggregate_evaluation predictions.csv aggregate-labels.csv --output agg.json
python -m trueintent.ranking_evaluation choices.csv counts.csv --output rank.json
python -m trueintent.intent_evaluation probs.csv human-counts.csv --output intent.json
python -m trueintent.uplift_evaluation choices.csv rct-outcomes.csv --output uplift.json

# 5. 研究预注册冻结与核验
python -m trueintent.preregistration freeze examples/preregistration-example.json
python -m trueintent.preregistration verify data/protocols/<experiment_id>.json

# 6. 启动零额外依赖 MCP stdio 服务（暴露 13 项全链路工具）
python -m trueintent.mcp_server
```

---

## 测试与目录结构

```powershell
# 后端快速回归测试（无 data/ 干净克隆环境下 183 passed / 2 skipped；下载公开数据集后 185 passed）
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m pytest backend\tests -m "not slow" -q

# 前端类型检查与生产构建
cd frontend && npm run build
```

- `backend/trueintent/`：FastAPI 服务、消费者模拟引擎、请求级缓存、跨接口多模型评委团、多场景中文 SSR 与温度寻优、免向量 Direct Likert 降级、VLM 读图、动态标定模拟有效样本量（ESS）、画像工厂与定向追问、13 工具 MCP Server、业务建模/校准/锁档/回流与 9 项公开基准
- `.agents/`：官方智能体插件包（`.agents/plugins/trueintent/`）与独立 Skill（`.agents/skills/trueintent/SKILL.md`）
- `extensions/chrome-sidebar/`：Manifest V3 Chrome / Edge 侧边栏扩展原型
- `frontend/src/`：React + TypeScript 模块化 4 工作区前端
- `Dockerfile` & `docker-compose.yml`：多阶段生产镜像与 Docker 一键编排
- `scripts/`：可复现公开评测脚本与 Windows 一键启动脚本
- `examples/`：60 条中文 SSR 压测语料、公开合成业务 Demo CSV、预注册与人群边际模板
- `docs/` & `reports/`：研发日志、数据契约与全部实验报告（不含第三方受限原始数据文件）

---

## 许可协议与商业授权（重要）

- 本仓库源码采用 [**PolyForm Noncommercial License 1.0.0**](LICENSE)（非商用源码开放协议，见 [`NOTICE`](NOTICE)）：
  - ✅ **免费允许**：个人学习、科研学术研究、非营利组织与教育机构使用、技术交流与提 Issue/PR；
  - ❌ **未经授权禁止商用**：任何商业用途（包括但不限于企业内部生产使用、打包售卖、付费 SaaS / 插件托管、商业项目交付等）均须事先获得作者书面商业授权。
- **商业授权联系邮箱**：`suncityldp@icloud.com`
- `data/` 目录默认加入 `.gitignore`，**仓库不随源码再分发任何第三方受限原始数据集**；
- 如获授权后将本工具用于企业内部真实业务数据，请务必在本地隔离环境运行，并遵守 [`CONTRIBUTING.md`](CONTRIBUTING.md) 中的数据隐私与防泄漏规范。

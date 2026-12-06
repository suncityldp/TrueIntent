# TrueIntent（真意）

![TrueIntent 头图。同一组模拟顾客面对两版空调方案，琥珀色与青绿色光线勾勒各自的购买意向。](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>AI 消费者模拟、中文 SSR 诊断与 NetCVR 转化校准工作台 · 源码公开，限非商业使用</strong><br/>
  <sub>Web 工作台 · 16 项全链路 MCP Server · Agent Skill / Plugin (v0.6.0) · Chrome 侧边栏视觉抓取扩展 · Docker 一键部署</sub>
</p>

<p align="center">
  <strong>简体中文</strong> | <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="Version: v0.6.0" src="https://img.shields.io/badge/Version-v0.6.0-blue.svg" />
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 16" src="https://img.shields.io/badge/MCP%20Tools-16-orange.svg" />
</p>

**TrueIntent（真意）** 面向营销方案对比、AI 消费者模拟（Semantic-Similarity Rating, SSR）与真实业务转化校准，致力于把**工程实现、方法有效性与商业有效性严格分层**——既支持低门槛离线/云端对比与挑刺改写，也提供可独立复算、防数据泄漏、全链路 SHA-256 存证的业务校准引擎与公开基准。

> **科学诚实声明**：未经真实历史成交校准的 AI 消费者模拟仅用于**探索性初筛与购买阻力诊断**，不能直接等同于真实 CTR、支付 CVR、NetCVR 或因果增量。系统强制展示**模拟有效样本量（ESS）**、成对位置偏置审计与模拟噪声区间；`v0.6.0` 已完成全套架构升级与两大公开真实数据基准实证，企业级前瞻业务验证状态仍保持为 `exploratory`，待真实企业前瞻 A/B 对账通过后晋升正式 `v1.0.0`。

---

## v0.6.0 核心升级亮点

- **真值隔离与价格认知审计（Anti-Leakage Comprehension Audit）**：物理隔离消费者可见刺激（`VisibleStimulus`）与后台核验账本（`GroundTruthLedger`），自动输出到手价误算率、价格乐观偏差、强制条件漏读清单与高退单风险预警。
- **双盲对称配对与随时有效早停**：新增 `counterbalanced_pairwise` 协议（双盲 `方案甲 / 方案乙 / neither`、顺序对冲、`position_bias_audit`）与随时有效置信序列早停（`fast_high_confidence` / `futility_equivalent`）。
- **Hybrid Gated SSR 与 3D 家电正交投影**：引入 `hybrid_gated` 门控修复“夸文案但拒绝买单”词汇正向陷阱（`lexical_positivity_trap`），新增 `appliance_3d_zh_v1` 锚点包（性价比 × 紧迫度 × 履约信任，零额外聊天调用）。
- **PDP 渐进式多图流与埋点画像反演**：两阶段首屏留存门控 + 相邻槽位视觉余弦冗余体检（`> 0.88` 预警）+ 家电前 3 槽实证核查；支持从脱敏会话漏斗分群与 90 天问答/差评反演带连续行为参数的真实画像面板。
- **Grouped OOF 无损校准、双塔 Cascaded NetCVR 与 ITT 利润三层 Regret**：小样本路由 `PairwiseDeltaGLM` + Grouped K-Fold OOF + Cross-Conformal 区间，支持高退单场景双塔级联净转化率（`f_CVR × (1 - f_RFR)`）与每百人净贡献利润回流复算。

---

## 为什么选择 TrueIntent？

| 能力维度 | 典型纯模拟库 / Skill（如 `TinyTroupe` / `EDSL` / `PyMC SSR`） | **TrueIntent（真意）v0.6.0** |
| :--- | :--- | :--- |
| **核心阶段** | 上半场：AI 扮演用户填问卷 / 开焦点小组 | **上半场 + 下半场**：隔离刺激感知审计 + 模拟挑刺 + **Grouped OOF & 双塔 NetCVR 真实校准与利润回流** |
| **中文 SSR 工程排雷** | 以英文语境为主，易踩英文向量极性塌缩与客套拒绝高分暗坑 | 内置极性余弦审计、**8 套中文场景锚点包**（含 3D 家电正交）、**`hybrid_gated` 门控防夸奖陷阱**与免向量 Direct Likert 自动降级 |
| **防 AI 瞎编与位置偏置** | 主要靠提示词约束，单模型单次打分 | **真值物理隔离审计** + **双盲顺序对冲配对（位置偏置审计）** + 程序化事实核查改写 + 跨接口多模型评委团 |
| **不确定性与防作弊** | 较少报告有效信息量与事前存证 | **ESS 有效样本量** + **随时有效早停** + **Cross-Conformal 有限样本区间** + **SHA-256 事前锁档与独立复算** |
| **使用形态** | 多为纯 Python 代码库 | **Web 工作台 + Docker + 16 工具零依赖 MCP/Skill 插件 + Chrome 侧边栏视口视觉抓取扩展** |

---

## 核心架构与四大工作区

```mermaid
flowchart LR
  A["1. 方案对比与感知审计<br/>真值物理隔离 / 8套锚点含3D家电<br/>埋点画像反演 / PDP多图流与冗余检测"] --> B["模拟与稳健引擎<br/>双盲对称配对 / Hybrid Gated / 早停<br/>请求级哈希缓存 / 多模型评委团 / ESS"]
  B --> C["2. 历史记录<br/>断点续跑 / 零调用重放<br/>犹豫顾客 What-if 追问 / SHA-256 锁档"]
  C -->|"导出事前 SSR / 认知特征"| D["3. 业务建模与 NetCVR<br/>Grouped OOF + Cross-Conformal<br/>PairwiseDeltaGLM / 双塔 NetCVR / ITT利润Regret"]
  E["4. 基准与诊断<br/>11 项公开实证基准<br/>中文 SSR 根因审计"] --> D
  F["轻入口生态 (v0.6.0)<br/>16 工具 MCP Server / Agent Skill & Plugin<br/>Chrome 视口截图+轮播抓取扩展"] --> B
  F --> D
```

1. **方案对比**：内置 3 套家电预设、4 套人群模板（含 **24 人中国家电标准分层面板**，上限 100 人），支持**埋点漏斗 + 90 天问答/差评反演真实画像**、一键生成跨行业分层画像与逻辑体检、可视化 IPF 权重校准、**8 套可插拔中文场景锚点包**（新增 `appliance_3d_zh_v1` 家电三维正交）、**刺激/真值物理隔离与价格认知审计**、**双盲顺序对冲成对比较（`counterbalanced_pairwise`）与位置偏置审计**、**随时有效早停**、**`hybrid_gated` 混合门控与免向量 Direct 降级**、**PDP 两阶段渐进式多图流与相邻视觉冗余检测**、请求级内容哈希缓存、跨接口多模型评委团、多模态 VLM 读图、模拟有效样本量（ESS）、事实核查改写与定向 What-if 追问。
2. **历史记录**：逐条持久化长任务（1～8 并发、取消、断点续跑、失败项定向重跑、零新增调用重放）、预测快照 SHA-256 锁定、真实结果回流与修订历史。
3. **业务建模**：支持 CSV/XLSX/JSON/Parquet 校验导入（兼容 `refunded_orders` / `net_paid_users` / `unit_margin` 等 NetCVR 与成本字段）、按实验 / 新 SKU / 时间严格分组留出、**Grouped K-Fold OOF 无损校准与 Cross-Conformal 有限样本区间**、小样本自适应路由（$G < 80$ 自动启用 `PairwiseDeltaGLM`）、**双塔级联 `CascadedNetCVRModel`**、AI 特征消融（内容向量 / SSR / Direct / 认知审计 / 3D 家电）、事前预测包 SHA-256 冻结、**ITT 口径毛/净转化率与每百人净贡献利润三层决策遗憾**复算与预注册自动判定（`PASS / FAIL / INCONCLUSIVE / BLOCKED`）。
4. **基准与诊断**：注册公开数据集基准（含最新 **Upworthy 小样本 OOF 稳定性压测** 与 **阿里 CASCADE 真实退款流 NetCVR 基准**）与中文 SSR 根因诊断面板，所有预测与标签分离存证并独立复算。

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
  * 仓库已自带 `v0.6.0` 完整插件目录：[`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json)（内含 `plugin.json`、`mcp_config.json`、7 条科学红线 `rules/AGENTS.md`、`skills/trueintent/SKILL.md` 与 `references/tools-v0.6.md` 全工具速查表），克隆仓库后在工作区内打开即自动发现。
* **方式 B：独立挂载 Skill（仅需 SOP 指导书与工具速查时）**
  * 将 [`.agents/skills/trueintent/`](.agents/skills/trueintent/SKILL.md)（含 `SKILL.md` 与 `references/tools-v0.6.md`）复制到你的项目 `.agents/skills/trueintent/` 或全局 Skills 目录即可。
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

### 3. 已暴露的 16 项全链路 MCP 工具（v0.6.0）

| 类别 | 工具名 | 作用 |
| :--- | :--- | :--- |
| **场景与画像** | `trueintent_list_anchor_packs` | 列出 8 套中文场景 SSR 锚点包（含 `appliance_3d_zh_v1` 家电三维正交） |
| | `trueintent_generate_personas` | 按任意业务场景与价格一键生成分层画像（离线秒出 / LLM 定制） |
| | `trueintent_validate_personas` | 对画像面板做逻辑体检（矛盾/重复/多样性/权重集中度） |
| | `trueintent_ground_personas_from_logs` | **v0.6.0 新增**：从脱敏会话漏斗分群与 90 天问答/差评反演带连续行为参数的真实画像 |
| **感知审计与模拟** | `trueintent_audit_stimulus_comprehension` | **v0.6.0 新增**：刺激/真值物理隔离感知审计（到手价误算率、乐观偏差、漏读条件与退单预警） |
| | `trueintent_evaluate_pdp_sequence` | **v0.6.0 新增**：商详 2～10 图渐进式首屏留存门控 + 相邻视觉余弦冗余（`>0.88`）体检 |
| | `trueintent_compare_offers` | 多方案对比（支持真值隔离、双盲顺序对冲成对比较、早停、`hybrid_gated`、3D 家电、VLM 读图、评委团与 ESS） |
| | `trueintent_followup_hesitant` | 对已保存实验中最犹豫的画像发起 1 轮假设追问（What-if） |
| | `trueintent_cache_status` | 查看或清空 SQLite 模型请求级内容哈希缓存 |
| | `trueintent_uncertainty_calibration` | 查看 ESS 的模型相关性 $\rho$ 标定状态（保守默认 vs 历史回流实证标定） |
| | `trueintent_optimize_ssr_temperature` | 基于验证集真人分布或得分网格寻优 SSR 温度参数 |
| **业务建模与 NetCVR** | `trueintent_import_business_data` | 校验并导入历史转化 CSV/XLSX/JSON/Parquet（兼容退单/净转化/成本列），输出质量报告与 SHA-256 |
| | `trueintent_list_business_imports` | 列出已导入的业务数据批次 |
| | `trueintent_train_business_model` | 分组防泄漏训练（Grouped OOF + Cross-Conformal + `PairwiseDeltaGLM` + 双塔 `CascadedNetCVRModel` + AI 特征消融） |
| | `trueintent_freeze_business_forecast` | 对新方案生成预测并打包 SHA-256 事前冻结凭证 |
| | `trueintent_reconcile_business_forecast` | 回流真实投放结果，独立复算指标、ITT 毛/净转化率与每百人净贡献利润三层 Regret 与预注册判定 |

### 4. 对话使用示例
挂载成功后，可以直接对 AI 助手说：
> *“用 TrueIntent 先对这款 2999 元一级能效空调做一次刺激-真值隔离的价格认知审计，再用双盲对称配对 + `hybrid_gated` + `appliance_3d_zh_v1` 对比两版详情页，最后对最犹豫的 5 个人追问：如果赠送 6 年免费压缩机质保和免拆旧费，他们会不会下单？”*
>
> *“把历史转化与退单数据导入 TrueIntent，启用 `oof_adaptive` 和 `target=net_paid_rate` 按 experiment 分组训练双塔 NetCVR 模型，冻结预测包并把留出 Net Log Loss / ECE 汇总给我。”*

---

## 三、Chrome / Edge 浏览器侧边栏扩展部署与使用（v0.6.0）

适合在逛京东、天猫、Amazon 等商品详情页、小红书/公众号创作后台或招聘网站时，**免复制粘贴、现场抓取首屏视口截图 + 轮播主图 + 价格券标浮层**直接跑对比：

1. 先启动 TrueIntent 后端服务（Docker `docker compose up` 或本地 `start-trueintent.ps1`，默认监听 `http://127.0.0.1:8000`）；
2. 在 Chrome 或 Edge 地址栏打开 `chrome://extensions`（或 `edge://extensions`），开启右上角 **开发者模式**；
3. 点击 **「加载已解压的扩展程序」**，选择仓库内的 [`extensions/chrome-sidebar`](extensions/chrome-sidebar) 目录；
4. 点击浏览器工具栏上的 TrueIntent 图标呼出侧边栏 $\rightarrow$ 点 **「探测本地模型」**（向量模型可留空自动走免向量 Direct 模式）$\rightarrow$ 点 **「一键抓取当前页面（含首屏截图上传 VLM）」** $\rightarrow$ 勾选真值隔离 / 双盲对称配对并微调方案 B，直接运行分层挑刺与犹豫顾客 What-if 追问。

> 详细说明见 [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md)。

---

## 公开数据实证

下表汇总本项目在公开数据集与本机可控环境下的全部可复现实验，详细方法、源文件哈希与完整指标见 [`docs/experiment-results.md`](docs/experiment-results.md) 与 `reports/`：

**v0.6.0 公开实证亮点**：在 Upworthy 固定 200 组留出集（1,441,820 曝光）的 12 次小样本重抽样（$G=20/30/40$）中，`PairwiseDeltaGLM + Grouped OOF` 将 Log Loss 估计方差压降 **64.6%～99.8%**，并挽救了 90% 预测区间塌缩（宽度由 `1.0000` 恢复至 `0.0265–0.0365`、覆盖率 `91.8%–96.5%`）；在真实淘宝高退单流（阿里/阿里妈妈 **CASCADE** WWW 2026，64,536 次点击、支付后退单率 51.10%）中，双塔级联 NetCVR 相比朴素毛转化基线将净转化 Log Loss 降低 **36.7%～37.0%**，Net ECE 缩小 **12.3×～19.2×**。[v0.6.0 公开实证报告](reports/v1-public-empirical-benchmarks.md)

**v0.4.1 独立复测**使用此前对照之外的 60 组 Upworthy 标题实验。Direct 和 SSR 的 Log Loss 点估计均优于结构化基线，按实验重抽样的 95% 区间均跨零。同模型六轮中文 A/A 中，6、12、24 画像的平均绝对分差分别为 0.105、0.131、0.100 分。 [复测报告](reports/release-041-validation.md)

| 评测维度 | 数据集 / 任务 | 核心实证结果 | 科学结论与边界 | 报告 |
| :--- | :--- | :--- | :--- | :--- |
| **v0.6.0：小样本 Grouped OOF 稳定性与覆盖率** | **Upworthy Confirmatory**（固定 200 组留出、1,441,820 曝光，12 轮 $G=20/30/40$ 抽样） | `PairwiseDeltaGLM + Grouped OOF` 相对 v0.4.1 三切分 CatBoost：Log Loss 方差降 **-99.82% / -64.59% / -98.90%**，ECE 降 **34.9%–75.0%**，90% 区间宽度 `1.0000 → 0.0265–0.0365`（实测覆盖 `91.75%–96.48%`） | 验证 Grouped OOF + Cross-Conformal 在中小样本下显著消除方差爆炸与区间塌缩；标签为点击率 | [报告](reports/v1-public-empirical-benchmarks.md) |
| **v0.6.0：高退单真实电商流双塔 NetCVR** | **Alibaba / Alimama CASCADE**（WWW 2026，4 天 64,536 点击、支付后退单率 51.10%） | 朴素毛转化模型高估真实 NetCVR（`1.055%`）近 **6 倍**；`v0.6.0` 双塔级联 NetCVR 使 Net Log Loss 降 **-36.7%～-37.0%**（`0.09425 → 0.05938`），Net ECE 降 **12.3×～19.2×**（`0.05309 → 0.00277`），90% 区间缩窄 **2.5×** | 在真实高退单电商流中验证毛/净转化分离建模的必要性；属观察性流量基准，非营销文案 A/B | [报告](reports/v1-public-empirical-benchmarks.md) |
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

# 3. 复现公开标杆案例（含 v0.6.0 Upworthy OOF 稳定性与阿里 CASCADE NetCVR 基准）
python scripts/evaluate_upworthy_business_ablation.py
python scripts/evaluate_twin_intent_distribution.py
python scripts/run_v1_upworthy_fixed_holdout_variance.py
python scripts/run_v1_cascade_netcvr_benchmark.py

# 4. 独立评测复算器（二分类 / 业务聚合 / 排序 / 五级意向 / 因果策略）
python -m trueintent.evaluation predictions.csv labels.csv --output eval.json
python -m trueintent.aggregate_evaluation predictions.csv aggregate-labels.csv --output agg.json
python -m trueintent.ranking_evaluation choices.csv counts.csv --output rank.json
python -m trueintent.intent_evaluation probs.csv human-counts.csv --output intent.json
python -m trueintent.uplift_evaluation choices.csv rct-outcomes.csv --output uplift.json

# 5. 研究预注册冻结与核验
python -m trueintent.preregistration freeze examples/preregistration-example.json
python -m trueintent.preregistration verify data/protocols/<experiment_id>.json

# 6. 启动零额外依赖 MCP stdio 服务（暴露 16 项全链路工具）
python -m trueintent.mcp_server
```

---

## 测试与目录结构

```powershell
# 后端快速回归测试（200 passed；完整回归覆盖 v0.6.0 隔离审计、对称配对、3D 家电、PDP 序列、OOF 与 NetCVR）
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m pytest backend\tests -m "not slow" -q

# 前端类型检查与生产构建
cd frontend && npm run build
```

- `backend/trueintent/`：FastAPI 服务、消费者模拟引擎、真值隔离认知审计（`comprehension_audit.py`）、PDP 渐进式多图流与视觉冗余体检（`pdp_sequence.py`）、埋点/问答画像反演（`persona_grounding.py`）、双盲对称配对与随时有效早停、`hybrid_gated` 与 3D 家电正交 SSR、16 工具 MCP Server、Grouped OOF + `PairwiseDeltaGLM` + 双塔 `CascadedNetCVRModel`（`business_estimators.py`）与公开基准评测器（`netcvr_benchmark.py`）
- `.agents/`：官方 `v0.6.0` 智能体插件包（`.agents/plugins/trueintent/`）与独立 Skill（`.agents/skills/trueintent/`，含 `references/tools-v0.6.md`）
- `extensions/chrome-sidebar/`：Manifest V3 Chrome / Edge 侧边栏扩展（支持首屏视口截图上传 VLM 与商详轮播/券标抓取）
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

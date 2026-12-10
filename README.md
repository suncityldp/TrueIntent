# TrueIntent（真意）

![TrueIntent 头图。同一组模拟顾客面对两版空调方案，琥珀色与青绿色光线勾勒各自的购买意向。](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>AI 消费者感知审计、双盲 SSR 模拟与 NetCVR 转化校准工作台 · 源码公开，限非商业使用</strong><br/>
  <sub>Web 工作台 · 16 项零依赖 MCP Server · 官方 Agent Skill / Plugin (v0.6.1) · Chrome 视口视觉抓取扩展 · Docker 一键部署</sub>
</p>

<p align="center">
  <strong>简体中文</strong> | <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="Version: v0.6.1" src="https://img.shields.io/badge/Version-v0.6.1-blue.svg" />
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 16" src="https://img.shields.io/badge/MCP%20Tools-16-orange.svg" />
  <img alt="Fast Regression: 206 Passed" src="https://img.shields.io/badge/Tests-206%20Passed-brightgreen.svg" />
</p>

<p align="center">
  <a href="#为什么需要-trueintent">设计动机</a> ·
  <a href="#系统架构与六大核心引擎">架构与能力</a> ·
  <a href="#公开真实数据实证">公开实证</a> ·
  <a href="#一web-工作台部署与上手">Web 部署</a> ·
  <a href="#二ai-agent-skill-与-16-工具-mcp-插件">Skill &amp; MCP</a> ·
  <a href="#三chrome--edge-视口视觉侧边栏扩展">浏览器扩展</a> ·
  <a href="#rest-api-与-cli-速查">API &amp; CLI</a> ·
  <a href="#许可协议与商业授权">许可协议</a>
</p>

**TrueIntent（真意）** 是一套面向电商与增长团队的**营销方案前测、消费者感知审计与真实业务转化校准工作台**。它的核心设计原则是将**工程实现、方法有效性与商业有效性严格分层**：上半场通过真值隔离、双盲对称配对、混合门控 SSR 与多图流审计低成本暴露转化阻力；下半场通过分组防泄漏留出、Grouped OOF 无损保形校准、双塔级联 NetCVR 与 SHA-256 事前锁档，将模拟特征与真实成交/退单/利润数据闭环对齐。

> **科学诚实声明**：未经真实历史成交校准的 AI 消费者模拟**仅用于探索性初筛、价格/条款防误导审计与购买阻力诊断**，绝不可直接等同于真实 CTR、支付 CVR、NetCVR 或因果增量。系统强制报告**模拟有效样本量（ESS）**、成对位置偏置审计与模拟噪声带。Upworthy 两轮决策有效性复测（Part C 439 组 + Part A 100 组）已落地：在真实显著配对上双盲对冲达 `68.57%`（越过 50% 门槛，显著高于 1–5 单体 `+10.71 pp`），但**未显著超越本地 TF-IDF 基线**且 OOF 加入 AI 特征增益跨零；Twin 问卷分布复现 KS `0.84`（40 款定价零样本 `ρ ≈ -0.10`）；Upworthy OOF 与阿里 CASCADE 基准证明校准管线与 NetCVR 口径的必要性，不证明双塔或模型本身增益（见[更正版报告](reports/v1-public-empirical-benchmarks.md)与[复测报告](reports/v061-upworthy-decision-validity-retest.md)）。企业级前瞻业务有效性状态保持 `exploratory`。

---

## 为什么需要 TrueIntent？

在真实电商营销前测中，直接拿大模型扮演消费者打分通常会踩中 **5 个隐蔽工程暗坑**。TrueIntent `v0.6.0` 针对每一项都提供了可审计的工程解：

| 常见暗坑 | 典型失效表现 | TrueIntent `v0.6.0` 工程解 |
| :--- | :--- | :--- |
| **1. 后台真值泄漏进提示词** | 把真实券后价、隐藏满减条件喂给 AI，导致 AI“装作看懂了”，掩盖页面价格不清与退单风险 | **刺激 / 真值物理隔离（`VisibleStimulus` vs `GroundTruthLedger`）**：AI 仅见页面文案与首屏图，自动计算到手价误算率、价格乐观偏差与条件漏读率 |
| **2. 客套拒绝与英文向量塌缩** | 消费者说“文案不错但我预算不够不买”，纯 SSR 却打出高分；英文偏置向量导致中文 L1/L5 极性余弦达 `0.95` | **`hybrid_gated` 混合门控**拦截词汇正向陷阱（`lexical_positivity_trap`）+ **极性余弦/单调率审计** + 免向量 `direct_likert` 自动降级 |
| **3. 位置偏置与单次随机噪声** | 把方案 A 放前面就偏爱 A；小样本 3 人面板单次波动大却误当显著胜出 | **`counterbalanced_pairwise` 双盲顺序对冲**（`方案甲/乙/neither` + `position_bias_audit`）+ **随时有效早停** + **ESS 有效样本量**与跨接口多模型评委团 |
| **4. 小样本业务校准方差爆炸** | 企业仅有 20–40 组历史 A/B 时，传统三切分（训练/校准/区间）让模型样本饥饿，90% 区间退化为 `[0, 1]` | **Grouped K-Fold OOF + Cross-Conformal** 将样本利用率由 `41.7%` 提至 `75%–80%`，90% 区间经验覆盖率恢复到 `91.8%–96.5%`；小样本自动路由至强收缩的 **`PairwiseDeltaGLM`**（注意：近零信号下其点预测不优于池化均值） |
| **5. 高退单品类毛/净转化倒挂** | 家电、服饰等品类支付后退单率高，按毛支付率选出的“赢家”可能因预期落差退单反而亏钱 | **以净转化为训练目标（`net_paid_rate`）** + 可选双塔级联 `CascadedNetCVRModel`（$f_{\text{CVR}} \times (1 - f_{\text{RFR}})$，CASCADE 上相对单塔**未见增益**）+ **ITT 口径毛/净转化率与每百人净贡献利润三层 Regret** |

### 与典型纯模拟开源工具的定位差异

| 维度 | 典型纯模拟库 / Skill（如 `TinyTroupe` / `EDSL` / `PyMC SSR`） | **TrueIntent（真意）v0.6.0** |
| :--- | :--- | :--- |
| **闭环范围** | 上半场：AI 扮演用户填问卷 / 开焦点小组 | **上半场 + 下半场**：隔离感知审计 + 双盲模拟挑刺 + **Grouped OOF & 双塔 NetCVR 真实校准与利润回流** |
| **中文 SSR 稳健性** | 以英文为主，缺少中文极性与反讽防护 | **8 套中文场景锚点包**（含 3D 家电正交）、`hybrid_gated` 门控、温度网格寻优与免向量 Direct 降级 |
| **防幻觉与防作弊** | 主要靠提示词约束，缺少事前存证 | 真值隔离审计 + 程序化事实核查改写 + **SHA-256 事前锁档与独立复算** + 脱敏分配日志核验 |
| **交互与集成形态** | 多为纯 Python 脚手架 | **Web 工作台 + Docker + 16 工具零依赖 MCP/Skill 插件 + Chrome 视口视觉侧边栏扩展** |

---

## 系统架构与六大核心引擎

```mermaid
flowchart LR
  subgraph S1["上半场：感知审计与稳健模拟"]
    A["人群与刺激输入<br/>埋点+90天问答画像反演 / 行业画像体检<br/>刺激-真值物理隔离 / PDP 2–10 槽多图流"] --> B["核心模拟引擎<br/>双盲顺序对冲配对 + 随时有效早停<br/>Hybrid Gated + 3D 家电正交 SSR<br/>VLM 读图 / 哈希缓存 / 跨接口评委团"]
    B --> C["诊断与追问<br/>ESS 有效样本量 / 位置偏置审计<br/>犹豫顾客 1 轮 What-if 追问 / 事实核查改写"]
  end

  subgraph S2["下半场：防泄漏校准与利润闭环"]
    D["业务建模与 NetCVR<br/>按实验/SKU/时间严格分组留出<br/>Grouped OOF + Cross-Conformal<br/>PairwiseDeltaGLM / 双塔 Cascaded NetCVR"] --> E["事前存证与独立复算<br/>SHA-256 不可变预测包冻结<br/>ITT 三层毛/净转化与净贡献利润 Regret<br/>预注册自动判定 PASS/FAIL/INCONCLUSIVE"]
  end

  subgraph S3["轻入口生态 & 公开基准"]
    F["16 工具零依赖 MCP Server<br/>官方插件包 & 独立 Skill<br/>Chrome 视口截图+轮播抓取扩展"]
    G["12 项公开真实数据基准<br/>Upworthy Part C+A 复测 / OOF / 阿里 CASCADE<br/>Twin-2K-500 / REES46 / Hillstrom"]
  end

  C -->|"导出事前 SSR / 认知 / 3D 特征"| D
  F --> A
  F --> D
  G --> D
```

### 六大核心引擎（v0.6.0）

1. **刺激 / 真值物理隔离与价格认知审计（`comprehension_audit.py`）**
   - 将消费者可见信息（`VisibleStimulus`：主文案、卖点、首屏图）与后台真实账本（`GroundTruthLedger`：真实到手价、满减/国补前提条件）物理隔离；
   - 自动量化**到手价误算率（`price_unknown_rate`）**、**价格乐观偏差（`price_optimism_bias`）**、**强制条件漏读率（`condition_miss_rate`）**，并在发现消费者普遍高估优惠时触发**高退单风险预警**。
2. **双盲对称配对、随时有效早停与混合门控 3D SSR（`runner.py`, `ssr.py`, `uncertainty.py`）**
   - `counterbalanced_pairwise` 协议以双盲 `方案甲 / 方案乙 / neither` 呈现，对小面板（$N \le 12$）自动执行 AB/BA 双轮对调，大面板按 50/50 分层对调，强制输出 `position_bias_audit`（交换一致率与首位置偏置）；
   - 支持**随时有效置信序列早停**（`early_stopping=True`），在高置信胜出（`fast_high_confidence`）或无差异无效（`futility_equivalent`）时提前止损节省 Token；
   - `hybrid_gated` 结合语义向量与显式拒绝门控拦截“夸文案但拒绝买单”陷阱；新增 `appliance_3d_zh_v1` 家电三维正交锚点包（**性价比 × 紧迫度 × 履约信任**），零额外聊天调用即可拆解阻力维度。
3. **PDP 渐进式多图流与埋点画像反演（`pdp_sequence.py`, `persona_grounding.py`）**
   - **PDP 多图流审计**：支持 2～10 个媒体槽位，先做首屏留存门控（低意向直接跳出，节省后续多模态 Token），再按滑动顺序累计证据增益；自动检测相邻槽位视觉余弦冗余（`> 0.88` 预警）及家电前 3 槽实证缺口（`video_keyframe` / `spec_card`）；
   - **埋点与问答反演画像**：导入脱敏会话漏斗分群统计与 90 天商详评论/客服高频痛点词表，过滤秒跳噪声，反演带 5 维连续行为参数与真实 `verification_checklist` 的消费者面板。
4. **Web 四大工作区与断点续跑工作台（`frontend/src/`, `storage.py`）**
   - **方案对比**：3 套家电预设 + 4 套人群模板（含 24 人中国家电标准分层面板，上限 100 人）、跨行业画像工厂与逻辑体检、IPF 权重校准、8 套中文场景锚点包、结构化优惠试算、事实核查改写、跨接口多模型评委团、VLM 读图与 1 轮犹豫顾客 What-if 追问；
   - **历史记录**：1～8 并发长任务逐条落库、取消、断点续跑、失败项定向重跑、零新增调用 SSR 重放、预测快照 SHA-256 锁定与真实结果版本追踪；
   - **业务建模**：CSV/XLSX/JSON/Parquet 质量校验导入、`oof_adaptive` 与 `net_paid_rate` 一键切换、样本量分级护栏提示、预测包冻结与 ITT 利润三层 Regret 回流复算面板；
   - **基准与诊断**：集中查看公开实证基准与中文 SSR 向量极性根因审计。
5. **Grouped OOF 无损校准、双塔 Cascaded NetCVR 与 ITT 利润三层 Regret（`business_training.py`, `business_estimators.py`, `business_reconcile.py`）**
   - **防泄漏分组切分**：严格按 `experiment`、`sku`（未见新品）或 `time` 分组留出，杜绝同一实验跨集泄漏；
   - **样本量自适应护栏与无损 OOF**：默认启用 Grouped K-Fold OOF 校准 + Cross-Conformal 有限样本预测区间；中小样本（$G < 80$）自动推荐组内去均值 L2 正则 **`PairwiseDeltaGLM`**（搭配经验贝叶斯人群基线），避免树模型过拟合；
   - **双塔级联净转化率**：存在退单列（`refunded_orders` / `net_paid_users`）时，自动训练 `CascadedNetCVRModel` 分别估计毛转化率与支付后退单率并结合延迟置信度；回流复算输出 **ITT 口径毛转化率、净转化率与每百名分配用户净贡献利润**三层决策遗憾。
6. **轻入口生态：16 工具零依赖 MCP + 官方插件/Skill + Chrome 视口扩展**
   - 纯 Python 标准库 JSON-RPC 2.0 MCP stdio 服务，无需前端构建与 8000 端口服务即可接入 Claude Code / Cursor / Antigravity / Windsurf / Cherry Studio；
   - Chrome / Edge Manifest V3 侧边栏支持一键捕获当前视口截图上传 VLM，自动解析京东/天猫/Amazon 主图轮播与价格券标浮层。

---

## 公开真实数据实证

所有实证均基于**公开开源数据集或本机可控实验**，零企业私有数据，源码与脚本可直接复现（完整索引见 [`docs/experiment-results.md`](docs/experiment-results.md) 与 [`reports/v1-public-empirical-benchmarks.md`](reports/v1-public-empirical-benchmarks.md)）。

### 实证焦点 1：小样本 Grouped OOF 区间覆盖（Upworthy Confirmatory，v0.6.1 更正版）

> 冻结 **200 组独立随机 A/B 实验（1,441,820 次曝光）**为统一留出集，从剩余实验池中独立抽样 12 轮 $G \in \{20, 30, 40\}$ 小样本训练集（复现脚本：`scripts/run_v1_upworthy_fixed_holdout_variance.py`）。特征仅为标题词数 / 问句 / 含数字三项近零信号表层特征，**本实验不含 AI 模拟特征**。

| 训练规模 | 方法 | 留出 Log Loss ↓ | 估计标准差 ↓ | ECE ↓ | 90% 区间覆盖率 | 90% 区间均宽 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **G=20** | 朴素池化均值 + 经验分位区间（基线） | **0.062244** | **0.000099** | 0.001323 | 85.8%（欠覆盖） | 0.0241 |
| **G=20** | v0.4.1 三切分 CatBoost + Platt | 0.065199 | 0.003377 | 0.004922 | 100%（退化为 [0,1]） | 1.0000 |
| **G=20** | v0.6 `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062299 | 0.000141 | **0.001229** | **96.5%** | 0.0365 |
| **G=30** | 朴素池化均值 + 经验分位区间（基线） | **0.062292** | **0.000192** | 0.001531 | 88.0%（欠覆盖） | 0.0280 |
| **G=30** | v0.4.1 三切分 CatBoost + Platt | 0.062999 | 0.000609 | 0.002670 | 100%（退化） | 1.0000 |
| **G=30** | v0.6 `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062421 | 0.000362 | 0.001738 | **94.5%** | 0.0322 |
| **G=40** | 朴素池化均值 + 经验分位区间（基线） | **0.062203** | **0.000052** | **0.001131** | 86.7%（欠覆盖） | 0.0241 |
| **G=40** | v0.4.1 三切分 CatBoost + Platt | 0.063435 | 0.001620 | 0.003830 | 100%（退化） | 1.0000 |
| **G=40** | v0.6 `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062282 | 0.000170 | 0.001194 | **91.8%** | 0.0265 |

**结论**：v0.6 管线修复了旧版小样本区间退化，90% 区间覆盖率接近名义水平（朴素区间系统性欠覆盖）；但在近零信号特征下，**任何模型的点预测都不优于池化均值**。v0.6.0 版本“方差降 64.6%–99.8%”的表述已撤回。

### 实证焦点 2：高退单真实淘宝流 NetCVR（阿里妈妈 CASCADE，WWW 2026，v0.6.1 更正版）

> 来自 Hugging Face `alimamaTech/CASCADE`（Apache-2.0）4 个自然日真实淘宝流水：**64,536 次点击**，毛支付率 `6.79%`，**支付后退单率 `51.10%`**（中位退单延迟 114.5 小时），NetCVR `3.32%`；29/10 组分组留出，留出集 NetCVR = `1.055%`（复现脚本：`scripts/run_v1_cascade_netcvr_benchmark.py`）。数值特征为 slot 哈希代理，仅 10 个留出组，属探索性。

| 模型（在真实 NetCVR 上评估） | Net Log Loss ↓ | Net ECE ↓ | 预测均值（真实 1.055%） |
| :--- | :---: | :---: | :---: |
| *参照：毛转化 CatBoost + Platt（目标错配）* | *0.094252* | *0.053093* | *6.364%（高估约 6×）* |
| **净转化历史均值（公平基线）** | **0.059613** | 0.005507 | 1.606% |
| 净转化 Logistic + OOF Platt（单塔） | 0.059379 | 0.004347 | 1.490% |
| 净转化 CatBoost + OOF Platt（单塔） | 0.059419 | 0.005096 | 1.565% |
| 净转化 `PairwiseDeltaGLM` + OOF Platt | 0.059528 | 0.005487 | 1.604% |
| 双塔级联 `CascadedNetCVRModel` + OOF Platt | 0.059642 | 0.004303 | 1.485% |

**配对 Bootstrap（按 campaign，95% 区间）**：双塔 + Platt 相对单塔 Logistic 的 Log Loss 增益 `−0.000263 [−0.000958, +0.000107]`，相对历史均值 `−0.000029 [−0.001119, +0.000747]`，均跨 0；仅单塔 CatBoost 相对历史均值有极小但不跨 0 的增益（`+0.000194`）。

**结论**：能成立的是**口径**结论——高退单场景下用毛支付率冒充 NetCVR 会高估约 6 倍，训练目标必须是净转化；**双塔级联架构在该数据上未见增益**。v0.6.0 版本“Net Log Loss −37% 归功双塔”的表述已撤回。

### 实证焦点 3：Upworthy 决策有效性复测（Part C + Part A，v0.6.1 新增）

> **Part C** 对已有 `qwen3.8-27b` 在 `exploratory.csv` 439 组留出对的 2,634 次调用做零新增调用按 $z$ 分层与 EB Oracle 噪声上限重算；**Part A** 从与探索集完全隔离的 `confirmatory.csv`（4,073 组池）按 `35/35/15/15` 分层冻结 100 组（40 批 / 400 次零工具子代理盲测）对比 `Monadic 1–5`、`Monadic 0–100`、`双盲对称 Pairwise` 与 Confirmatory TF-IDF（完整数据见 [`reports/v061-upworthy-decision-validity-retest.md`](reports/v061-upworthy-decision-validity-retest.md)）。

| 方法（Part A Confirmatory 盲测） | 显著合并 $z \ge 1.96$ (70) | 95% CI | 宏遗憾 (pp) | 平局率 | 总体 4,073 重加权 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **EB Oracle 理论上限** | **98.94%** | — | **0.0073** | — | **81.75%** |
| Confirmatory TF-IDF + Logistic | 62.86% | `[51.4%, 74.3%]` | **0.2811** | 0% | **52.46%** |
| Monadic 1–5 离散打分 | 57.86%（未过 50% 门） | `[48.6%, 67.1%]` | 0.3546 | **35.7%** | 47.80% |
| Monadic 0–100 精细打分 | 62.86% | `[50.7%, 73.6%]` | 0.3128 | 2.9% | 46.45% |
| **双盲对称 Pairwise（含 `neither`）** | **68.57%**（过 50% 门） | **`[58.6%, 77.9%]`** | 0.2907 | 8.6% | 48.67% |
| **双盲对称 Pairwise + 打分决平** | **67.86%** | `[57.1%, 77.9%]` | 0.2961 | 7.1% | **50.75%** |

- **协议与位置偏置**：`z >= 1.96` 上双盲成对准确率为 `68.57%`，显著超越 1–5 Monadic **`+10.71 pp`**（95% CI `[+0.71, +20.71]` 不跨 0）；Part C 中 `qwen3.8-27b` 无画像 3 次投票在 `z >= 1.96`（141 组）达 `68.09%`（`z >= 3.0` 达 `76.36%`），但实锤严重首位置偏置（A 占比 `43.13%`，$p=6.8\times 10^{-7}$），而 Part A 双盲成对首位置占比 `49.46%`（$p=0.942$，强迫选择 `50.00%`）。
- **克制边界**：未能显著战胜本地 TF-IDF（`z >= 1.96` 差值 CI `[-8.57, +20.02]` 跨零）；按全池重加权仅 `48.7%–50.7%`（全池 69.9% 为弱效应）；75/25 留出 Grouped OOF 加入 AI 特征在 `PairwiseDeltaGLM` 上增益跨零（`[-0.000048, +0.000308]`）。因此模拟器定位于**上线前初筛、合规与阻力诊断**，不可替代真实 A/B。

### 全部 12 项公开与可控实证总览

| 评测维度 | 数据集 / 任务 | 核心实证结果 | 科学结论与边界 | 报告 |
| :--- | :--- | :--- | :--- | :--- |
| **v0.6.1 决策有效性复测** | **Upworthy Part C + Part A**（439 组历史分层 + 100 组未见 Confirmatory 盲测） | $z \ge 1.96$ 双盲成对 **`68.57%`**（`qwen27b` `68.09%`），显著胜 1–5 Monadic **`+10.71 pp`**，位置零偏（`49.46%`）；vs TF-IDF 跨零；全池重加权 `48.7%–50.7%` | 证实显著配对可初筛且必须用对称配对/`0–100` 替代 1–5 离散；未超 TF-IDF、不可代 A/B；英文点击代理 | [报告](reports/v061-upworthy-decision-validity-retest.md) |
| **v0.6 小样本 OOF 区间覆盖** | **Upworthy Confirmatory**（固定 200 组留出、144 万曝光、12 轮 $G=20/30/40$） | 90% 区间由退化的 `1.0000` 恢复至 `0.0265–0.0365`（覆盖 `91.8%–96.5%`）；点预测与池化均值基线持平或略差 | 只证明管线工程正确性；近零信号特征、无 AI 特征、标签为点击率 | [报告](reports/v1-public-empirical-benchmarks.md) |
| **v0.6 高退单 NetCVR 口径** | **Alibaba CASCADE**（WWW 2026，64,536 点击、退单率 51.10%） | 毛转化冒充净转化高估约 6×；净转化模型之间及与历史均值基本不可区分；双塔相对单塔未见增益 | 支持“训练目标须为净转化”；不支持“双塔架构更优”；观察性流量，非文案 A/B | [报告](reports/v1-public-empirical-benchmarks.md) |
| **A/B 业务建模 + AI 特征消融** | **Upworthy Research Archive**（120 组随机 A/B、93.7 万曝光 + 60 组独立复测） | `catboost_plus_ssr_platt` Log Loss **0.063455** / ECE **0.00102**（降 **32×**）；60 组复测点估计均优但按实验 95% 区间跨零 | 概率校准贡献最大；SSR 增量在点击基准上为探索性正方向 | [消融](reports/开源案例-Upworthy真实AB文案AI特征消融.md) / [复测](reports/release-041-validation.md) |
| **真人 5 级意向 & 40 商品定价** | **Twin-2K-500**（4,410 份 5 级调查 + 40 款带价商品 N=2,058/款） | 5 级分布：`BGE-M3 SSR` KS **0.8378** / Wasserstein **0.3647**（优于 Direct 与均匀基线）；40 商品零样本：`ρ ≈ -0.10`（真人重测 `+0.735`） | 复现 SSR 分布平滑优势，同时反证**未校准零样本模拟不可替代真实转化数据** | [报告](reports/开源案例-Twin2K500真人五级意向分布复现.md) |
| **中文 SSR 根因与向量横评** | 4 份历史控制日志（180 向量）+ 60 条 9 类中文家电压测语料 | `nomic-embed-text-v1.5` 极性塌缩（`cos=0.9468`）；换 **`bge-m3`** 后 `cos=0.5758`、0 预警、5/5 对比组通过；Direct 对客套拒绝/反讽更准（`ρ=0.940 vs 0.808`） | 直接催生 `v0.6.0` 的 `hybrid_gated` 混合门控与极性健康检查 | [根因](reports/SSR-中文测量失真根因诊断.md) / [横评](reports/中文向量模型-SSR压测横评.md) |
| **跨预算价格控制 & 大面板 A/A** | `qwen3.8-27b` + `bge-m3`（`zh-v0.2`） | 降价（2999→2399）**3/3 轮正向**（`+0.321`，价格敏感群 `+0.862`）；24 人 A/A 噪声由 `0.186` 降至 **`0.0122`**（动作一致 87.5%） | 工程控制全部通过；小样本子群（4 人）仍有波动，需报告 ESS | [报告](reports/BGE-M3中文控制与大面板实测报告.md) |
| **电子家电事件 & 新 SKU 泛化** | **REES46 电子家电**（67.6 万首次浏览、26.2 万时间留出） | Logistic Log Loss `0.16619 → 0.16003`；7,180 款未见 SKU 改善 `0.00228` | 验证结构化基线与新 SKU 诊断；无营销文案与支付凭证 | [报告](reports/REES46-电子家电事件转化基线.md) |
| **随机实验因果增量（RCT）** | **Hillstrom 邮件 RCT**（64,000 人三组随机实验） | 男装/女装邮件购买率 `+0.681pp / +0.311pp`，人均消费 `+$0.77 / +$0.42`；二元 IPW 复算通过 | 验证因果增量与策略价值独立复算器；缺邮件原文与 SKU 价格 | [报告](reports/Hillstrom-首轮评测.md) |
| **其他公开会话 / 行为 / 零售基准** | **UCI**（12,330 会话）、**OPeRA**（5,856 动作）、**84.51° completejourney**（147 万交易） | 全部提供冻结哈希、留出基线与可复算产物 | 覆盖会话转化、下一步动作与观察性用券复购 | [总索引](docs/experiment-results.md) |

---

## 一、Web 工作台部署与上手

### 1. 模型与评分模式选择

支持任意兼容 OpenAI `/v1/chat/completions` 的模型服务（本地 LM Studio / Ollama / llama.cpp，或 OpenAI / DeepSeek / 硅基流动 / OpenRouter 等云端 API；API Key 仅当次内存使用，绝不落库）：

| 评分模式 | 所需向量模型 | 适用场景 |
| :--- | :--- | :--- |
| **`hybrid_gated`（v0.6.0 推荐）** | `text-embedding-bge-m3` 或 `Qwen3-Embedding` | 兼顾中文 SSR 分布平滑与显式拒绝门控，防止“夸文案不下单”高分陷阱，同时支持 3D 家电正交投影 |
| **`direct_likert`（零门槛极速体验）** | **无需向量模型（留空自动降级）** | 免部署本地向量服务，支持结构化 1～5 + **0–100 精细打分（`intent_score_0_100`）**打破平局、对称配对、ESS 与 What-if 追问 |
| **`ssr`（纯语义相似度评分）** | `text-embedding-bge-m3`（避免 `nomic-embed-text-v1.5`） | 与原始 SSR 论文及历史基准做严格对照 |

### 2. 部署方式

**方式 A：Docker 一键部署（推荐，免装 Python 与 Node）**

```bash
git clone https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
docker compose up --build
```

启动后访问 `http://127.0.0.1:8000`（容器已映射 `host.docker.internal`，宿主机 LM Studio / Ollama 可直接填写 `http://host.docker.internal:1234/v1`；所有 SQLite 状态与产物持久化在 `./data`）。

**方式 B：本地源码部署（Python >= 3.11，Node.js >= 20）**

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend; npm install; npm run build; cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-trueintent.ps1
```

```bash
# Linux / macOS
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install && npm run build)
PYTHONPATH=backend uvicorn trueintent.api:app --host 127.0.0.1 --port 8000
```

### 3. 五分钟快速上手（v0.6.0 全流程）

打开工作台后可直接点 **「打开示例」**，无需模型与 API Key 即可预览完整报告。

1. **连接模型**：点击右上角 **「模型连接 → 一键探测本机」**（自动探测 `1234 / 1235 / 11434 / 8080`），或填写云端 OpenAI 兼容地址；无向量模型时留空自动走 `direct_likert`，有 `bge-m3` 时推荐启用 `hybrid_gated`。
2. **构建与体检人群**：点击 **「一键生成行业画像」** 并跑 **「画像逻辑体检」**，或通过 `/api/personas/ground`（及 MCP）导入脱敏漏斗分群 + 90 天问答/差评反演真实画像。
3. **运行隔离对比与 What-if 追问**：2 方案默认推荐**双盲对称配对（`counterbalanced_pairwise`）**，2～8 方案可用 Monadic（支持 `0–100` 精细分打破 1–5 平局）；可选挂载方案海报或开启 VLM 读图、**刺激/真值隔离**与 **早停**，查看 ESS、位置偏置审计与 3D 家电阻力维度，并对低分犹豫顾客发起 1 轮 **What-if 追问**。
4. **业务建模与 NetCVR 闭环**：在「业务建模」下载配套合成示例（[训练数据](examples/open-source-synthetic-business-demo.csv) / [事前输入](examples/synthetic-business-demo-prediction.csv) / [回流结果](examples/synthetic-business-demo-outcomes.csv)），选择 **`oof_adaptive`**（若含退单列可切至 **`net_paid_rate`**）按 `experiment` 分组训练，冻结 SHA-256 预测包后上传回流表查看 ITT 毛/净转化与净贡献利润三层 Regret。

---

## 二、AI Agent Skill 与 16 工具 MCP 插件

TrueIntent 内置**零额外依赖**的标准库 JSON-RPC 2.0 MCP stdio 服务（[`backend/trueintent/mcp_server.py`](backend/trueintent/mcp_server.py)），并将 **16 项工具 + 7 条科学诚实红线 + 6 步实验 SOP + 参数配方速查表** 打包成了官方插件与独立 Skill（仅需安装 Python 后端依赖，**无需构建前端、无需启动 8000 端口服务**）。

### 1. 三种接入方式

- **方式 A：官方插件全家桶（Antigravity / Claude Code 自动发现）**
  - 目录：[`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json)，内置 `plugin.json` (`v0.6.0`)、`mcp_config.json`、7 条红线 [`rules/AGENTS.md`](.agents/plugins/trueintent/rules/AGENTS.md)、6 步工作流 [`skills/trueintent/SKILL.md`](.agents/plugins/trueintent/skills/trueintent/SKILL.md) 与 [`references/tools-v0.6.md`](.agents/plugins/trueintent/skills/trueintent/references/tools-v0.6.md)。
- **方式 B：独立 Agent Skill**
  - 将 [`.agents/skills/trueintent/`](.agents/skills/trueintent/SKILL.md)（含 `SKILL.md` 与 `references/tools-v0.6.md`）复制到任意项目的 `.agents/skills/trueintent/` 或全局 Skills 目录。
- **方式 C：通用 MCP 客户端配置（Cursor / Claude Desktop / Windsurf / Cherry Studio）**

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
> Windows 请将 `command` 指向 `C:\path\to\TrueIntent\.venv\Scripts\python.exe`。

### 2. 全部 16 项全链路 MCP 工具（v0.6.0）

| 类别 | 工具名 | 核心能力 |
| :--- | :--- | :--- |
| **场景与画像（4）** | `trueintent_list_anchor_packs` | 列出 8 套中文场景 SSR 锚点包（含 `appliance_3d_zh_v1` 家电三维正交） |
| | `trueintent_generate_personas` | 按任意业务场景与参考价一键生成分层画像（离线模板秒出 / LLM 定制） |
| | `trueintent_validate_personas` | 画像面板逻辑体检（预算矛盾、重复画像、多样性、权重集中度） |
| | `trueintent_ground_personas_from_logs` | **v0.6.0**：从脱敏会话漏斗分群与 90 天问答/差评反演带 5 维连续参数的真实画像 |
| **感知审计与模拟（7）** | `trueintent_audit_stimulus_comprehension` | **v0.6.0**：刺激/真值物理隔离审计（到手价误算率、乐观偏差、条件漏读与退单预警） |
| | `trueintent_evaluate_pdp_sequence` | **v0.6.0**：商详 2～10 图渐进式首屏留存门控 + 相邻视觉余弦冗余（`> 0.88`）体检 |
| | `trueintent_compare_offers` | 多方案对比（真值隔离、双盲顺序对冲、早停、`hybrid_gated`、3D 家电、VLM、缓存、评委团与 ESS） |
| | `trueintent_followup_hesitant` | 对已保存实验中最犹豫的 3～5 个画像发起 1 轮假设追问（What-if） |
| | `trueintent_cache_status` | 查看或清空 SQLite 模型请求级内容哈希缓存 |
| | `trueintent_uncertainty_calibration` | 查看 ESS 的模型相关性 $\rho$ 标定状态（保守默认 `0.25` vs 历史回流实证标定） |
| | `trueintent_optimize_ssr_temperature` | 基于真人 5 级分布或标量得分网格寻优 SSR 温度参数 |
| **业务建模与 NetCVR（5）** | `trueintent_import_business_data` | 校验并导入历史转化 CSV/XLSX/JSON/Parquet（兼容退单/净转化/成本列）并返回 SHA-256 |
| | `trueintent_list_business_imports` | 列出已导入的业务数据批次 |
| | `trueintent_train_business_model` | 分组防泄漏训练（Grouped OOF + Cross-Conformal + `PairwiseDeltaGLM` + 双塔 `CascadedNetCVRModel` + AI 特征消融） |
| | `trueintent_freeze_business_forecast` | 对新方案生成事前预测并打包不可变 SHA-256 冻结凭证 |
| | `trueintent_reconcile_business_forecast` | 回流真实结果，独立复算指标、ITT 毛/净转化与每百人净贡献利润三层 Regret 及预注册判定 |

### 3. 自然语言调度示例

> *“用 TrueIntent 先对这款 2999 元一级能效空调做一次刺激-真值隔离的价格认知审计，再用 `counterbalanced_pairwise` + `hybrid_gated` + `appliance_3d_zh_v1` 对比两版详情页，最后对最犹豫的 5 个人追问：如果赠送 6 年免费压缩机质保和免拆旧费，他们会不会下单？”*
>
> *“把历史转化与退单数据导入 TrueIntent，启用 `strategy=oof_adaptive` 和 `target=net_paid_rate` 按 `experiment` 分组训练双塔 NetCVR 模型，冻结预测包并把留出 Net Log Loss 与 ECE 汇总给我。”*

---

## 三、Chrome / Edge 视口视觉侧边栏扩展

在京东、天猫、Amazon 等真实商详页或内容/招聘后台中，免复制粘贴现场抓屏并做前测：

1. 启动 TrueIntent 后端服务（默认 `http://127.0.0.1:8000`）；
2. 打开 `chrome://extensions`（或 `edge://extensions`），开启 **开发者模式**；
3. 点击 **「加载已解压的扩展程序」**，选择 [`extensions/chrome-sidebar`](extensions/chrome-sidebar)；
4. 呼出侧边栏 $\rightarrow$ **探测本地模型** $\rightarrow$ **一键抓取当前页面**（自动调用 `captureVisibleTab` 捕获首屏视口截图并上传 `/api/materials/upload` 供 VLM 读图，同时提取主图轮播与价格/券标浮层）$\rightarrow$ 开启真值隔离或双盲对称配对，直接运行分层挑刺与 What-if 追问。

> 详细说明见 [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md)。

---

## REST API 与 CLI 速查

### 核心 REST API 分组（FastAPI）

| 能力域 | 关键接口 |
| :--- | :--- |
| **感知审计 / PDP / 画像** | `POST /api/comprehension/audit` · `POST /api/pdp-sequence/evaluate` · `POST /api/personas/ground` · `POST /api/personas/generate` · `POST /api/personas/validate` · `POST /api/materials/upload` |
| **实验模拟 / 追问 / 重放** | `POST /api/experiments` · `POST /api/experiments/{id}/followup` · `POST /api/experiments/{id}/replay` · `POST /api/experiments/{id}/ssr-features` · `POST /api/experiments/{id}/comprehension-features` · `POST /api/experiments/{id}/lock` |
| **业务建模 / 预测 / 回流** | `POST /api/business-data/imports` · `POST /api/business-models/train` · `POST /api/business-forecasts` · `POST /api/business-forecasts/{id}/reconciliations` · `POST /api/business-reconciliations/{id}/assignment-audit` |
| **基准与独立评测** | `GET /api/benchmarks` · `POST /api/evaluations/run` · `POST /api/evaluations/ranking/run` · `POST /api/evaluations/intent/run` · `POST /api/evaluations/uplift/run` |

### 常用 CLI 命令

先激活虚拟环境并设置 `PYTHONPATH=backend`：

```powershell
# 1. 下载并 SHA-256 核验公开数据集（仅存本地被忽略的 data/）
python -m trueintent.download upworthy
python -m trueintent.download twin-persona
python -m trueintent.download hillstrom
python -m trueintent.download rees46-electronics

# 2. 复现公开标杆（含 v0.6.1 Upworthy Part C/A 决策有效性复测、OOF 稳定性 & 阿里 CASCADE NetCVR）
python scripts/analyze_upworthy_part_c_strata.py
python scripts/prepare_upworthy_v061_retest.py
python scripts/evaluate_upworthy_v061_retest.py
python scripts/run_v1_upworthy_fixed_holdout_variance.py
python scripts/run_v1_cascade_netcvr_benchmark.py
python scripts/evaluate_upworthy_business_ablation.py
python scripts/evaluate_twin_intent_distribution.py

# 3. 中文 SSR 向量极性压测与 Direct vs SSR 对比
python -m trueintent.ssr_diagnostics audit-controls --output reports/ssr-root-cause-audit.json
python -m trueintent.ssr_diagnostics benchmark-embedding --base-url http://127.0.0.1:1235/v1 --embedding-model text-embedding-bge-m3 --anchor-version zh-v0.2 --output reports/my-embed.json

# 4. 独立评测复算器与预注册冻结
python -m trueintent.evaluation predictions.csv labels.csv --output eval.json
python -m trueintent.preregistration freeze examples/preregistration-example.json

# 5. 启动 16 工具零依赖 MCP stdio 服务
python -m trueintent.mcp_server
```

---

## 测试、目录结构与演进路线

```powershell
# 后端快速回归测试（206 passed，覆盖真值隔离、对称配对、3D 家电、PDP 序列、OOF 与 NetCVR）
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m pytest backend\tests -m "not slow" -q

# 前端类型检查与生产构建
cd frontend && npm run build
```

```text
TrueIntent/
├── backend/trueintent/
│   ├── comprehension_audit.py   # 刺激/真值物理隔离与价格认知审计
│   ├── pdp_sequence.py          # PDP 两阶段首屏门控与视觉余弦冗余体检
│   ├── persona_grounding.py     # 埋点漏斗分群 + 90 天问答/差评画像反演
│   ├── runner.py / ssr.py       # 双盲对称配对、Hybrid Gated、3D 家电正交、早停与缓存
│   ├── business_training.py     # 分组防泄漏留出、Grouped OOF + Cross-Conformal
│   ├── business_estimators.py   # PairwiseDeltaGLM & 双塔 CascadedNetCVRModel
│   ├── business_reconcile.py    # SHA-256 事前锁档回流与 ITT 净贡献利润三层 Regret
│   ├── netcvr_benchmark.py      # 阿里 CASCADE & 预注册 Paired Bootstrap 评测器
│   ├── mcp_server.py            # 16 工具零依赖 JSON-RPC 2.0 MCP stdio 服务
│   └── api.py / storage.py      # FastAPI 服务与向后兼容 SQLite 持久化
├── frontend/src/                # React 19 + TypeScript 模块化 4 工作区前端
├── .agents/
│   ├── plugins/trueintent/      # 官方 v0.6.1 智能体插件包（含 7 条红线与 16 工具速查）
│   └── skills/trueintent/       # 独立 Agent Skill 与 references/tools-v0.6.md
├── extensions/chrome-sidebar/   # Manifest V3 浏览器视口截图 + 商详抓取侧边栏
├── scripts/                     # 公开基准复现脚本与 Windows 一键启动脚本
├── examples/                    # 60 条中文压测语料、合成业务演示表、预注册与边际模板
└── docs/ & reports/             # 研发日志、实验总索引与全部可复现实验报告
```

### 从 `v0.6.1` 到正式 `v1.0.0` 的晋升标准

- **`v0.6.1`（当前版本，诚实性补丁）**：补朴素基线并更正两项公开实证口径（双塔未见增益、近零信号下模型不优于池化均值）；早停改为按种子分群分层轮转取画像；真值隔离改为自动模式（提供可见刺激或真值账本即隔离，否则每次运行标记 `ground_truth_exposed_legacy`）；`206/206` 快速回归通过。
- **`v0.6.0`**：全套架构能力、16 工具 MCP/Skill 插件、Chrome 视觉扩展与 11 项公开/可控实证；
- **正式 `v1.0.0` 门槛**：需在真实企业/店铺环境中完成 **15～25 组事前 SHA-256 锁档的前瞻随机 A/B 对账**，并验证真实业务口径下的 NetCVR 与净贡献利润决策遗憾改善，达成 `prospectively_validated`。

---

## 许可协议与商业授权

- 本仓库源码采用 [**PolyForm Noncommercial License 1.0.0**](LICENSE)（非商用源码开放协议，详见 [`NOTICE`](NOTICE)）：
  - ✅ **免费允许**：个人学习、科研学术研究、非营利组织与教育机构使用、技术交流与提交 Issue/PR；
  - ❌ **未经授权禁止商用**：任何商业用途（包括但不限于企业内部生产使用、打包售卖、付费 SaaS / 插件托管、商业项目交付等）均须事先获得作者书面商业授权。
- **商业授权联系邮箱**：`suncityldp@icloud.com`
- `data/` 目录默认在 `.gitignore` 中忽略，**本仓库不随源码再分发任何第三方受限原始数据集**；
- 获授权用于企业真实业务数据时，请务必在本地隔离环境部署，并遵守 [`CONTRIBUTING.md`](CONTRIBUTING.md) 中的数据脱敏与防泄漏规范。

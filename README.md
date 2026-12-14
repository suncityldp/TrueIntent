# TrueIntent（真意）

![TrueIntent 头图。同一组模拟顾客面对两版空调方案，琥珀色与青绿色光线勾勒各自的购买意向。](docs/assets/trueintent-hero.png)

<p align="center">
  <strong>商品、文案、定价与手机 App 购买流程上线前，先让一群 AI 挑刺顾客帮你把关排雷</strong><br/>
  <sub>Web 五合一工作台 · 手机扫码传录屏/长图 · 6 标签页全场景浏览器侧边栏 · 24 工具零依赖 MCP / 零 API Key 宿主代评 (v0.8.0) · 源码公开，限非商业使用</sub>
</p>

<p align="center">
  <strong>简体中文</strong> | <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="Version: v0.8.0" src="https://img.shields.io/badge/Version-v0.8.0-blue.svg" />
  <img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-red.svg" />
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" />
  <img alt="Node 20+" src="https://img.shields.io/badge/Node-20%2B-339933.svg" />
  <a href="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/suncityldp/TrueIntent/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="MCP Tools: 24" src="https://img.shields.io/badge/MCP%20Tools-24-orange.svg" />
  <img alt="Fast Regression: 221 Passed" src="https://img.shields.io/badge/Tests-221%20Passed-brightgreen.svg" />
</p>

<p align="center">
  <a href="#它能帮你解决哪-5-件事">五大场景</a> ·
  <a href="#三种最快上手方式">3 分钟上手</a> ·
  <a href="#怎么接模型最省事">连接模型</a> ·
  <a href="#为什么不直接问大模型">防偏心机制</a> ·
  <a href="#用真实历史数据校准">真实数据校准</a> ·
  <a href="#公开实证与学术研究数据">公开实证</a> ·
  <a href="#工具与接口速查">工具与 API</a> ·
  <a href="#许可协议与商业授权">许可协议</a>
</p>

---

**TrueIntent（真意）** 是一套专门给电商运营、产品与增长团队使用的**上线前把关工具**：在花钱投流或正式改版之前，先用它排查促销文案会不会误导顾客、**手机扫码录屏诊断淘宝/抖音/拼多多等 App 多步下单链路**、把自家商品放到竞品货架里看会输给谁、试探新品卖什么价位最稳，再根据真实成交与退单数据校准判断门槛。

> **说清楚边界**：未经真实历史成交校准的 AI 模拟，本质是**上线前低成本排雷与顾虑诊断**，绝不等于真实点击率、成交率（CVR）或 GMV 预测。TrueIntent 会如实告诉你大约相当于多少位独立顾客的参考量（ESS）、存不存在顺位偏心，以及哪些差距其实在随机波动范围内。

---

**分支预览** · [方案决策台与浏览器复核名单](docs/review-budget.md)支持按首日点击、支付和退款比较 14 天净率。可以在 Web 里分配复核名额，再把 JSON 报告带到浏览器侧栏。

[家电活动盲测](docs/campaign.md) · 第 3 天按预计净贡献锁定方案，第 14 天核对全员结算、取消与客诉，支持内网离线复算。

[内容运营](docs/creator.md) · 同一作品比较两版标题或封面，按点击、5 秒留存、完播或关注选版。用首日数据估计 7 天和 30 天播放，并按平台、账号和作品形式滚动回测。

[发布前评估](docs/preflight.md) · 核对两版标题、封面和脚本，生成备选文案和横竖版封面。可用同账号历史检验点击、完播方向。

[封面盲评与受众留存](docs/creator-vision.md) · 交换两张图的顺序检查偏好，回查脚本原句，在本机抽取视频画面，按受众回测点击、5 秒留存、中段留存和完播。

[预测与复盘](docs/creator-ledger.md) · 发布前锁定标题、封面或开头的单变量预测，7 天后批量回填，分账号跟踪选版收益、概率校准与失误。

[图文联合评估](docs/creator-joint.md) · 交叉比较标题和封面，逐段检查前 30 秒画面。用同一场分流比较两种预测，从失误案例生成改稿并交换顺序复测。

## 它能帮你解决哪 5 件事

| 日常遇到的问题 | TrueIntent 怎么帮你排雷 | 能拿到什么直接结果 |
| :--- | :--- | :--- |
| **1. 两版文案 / 海报拿不准选哪张** | 自动打乱前后顺位让 AI 顾客两两盲测，只看页面可见信息，不剧透后台底价规则 | 胜出倾向、**为什么顾客还在犹豫**，以及追问一句补救承诺（如包退包拆旧）后多少人改口 |
| **2. 担心促销图被投诉或退单爆表** | **免大模型 0 成本瞬间扫描**：比对页面宣传话术与后台真实到手价、前置门槛、另计费项 | `0–100` 风险分、5 类常见客诉坑定位、可一键复制给美工/运营的**合规披露核对清单**（可选叠加 AI 试读核对） |
| **3. 自家商品和竞品摆一起总吃亏** | 把自家品和 1–5 个竞品同屏陈列并允许顾客选**「都不买」**，盲测时隐藏「自家」身份并轮换位置 | 选择份额分布、**到底被哪家竞品抢走了哪类人**，以及观望放弃率 |
| **4. 新品概念与定价怕太贵或卖便宜了** | 一组顾客测 2–6 个阶梯价格找销量断崖，或通过四问测出 **PMC–PME 心理可接受价带**，也支持多个新品卖点方向 PK | 最陡涨价断崖点、**低于怀疑质量 / 最甜平衡价 / 高于弃购上限**四点价带、各方向打动点与顾虑点 |
| **5. App 端多步下单流程太长，不知哪一屏劝退** | **手机扫码传录屏/多图/滚动长图**自动抽关键帧（`v0.8.0`），模拟顾客走第 `k` 步时**严格隐藏后续步骤** | 步级留存漏斗、**头号劝退步**、选 SKU/结算时的**心理涨价落差曲线**，支持新旧双链路 A/B 对比 |

---

## 三种最快上手方式

### 方式一：打开网页工作台（推荐 · 可零配置免模型先试用 / 支持手机扫码连传）

**Docker 一键启动（不用装 Python / Node）：**

```bash
git clone https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
docker compose up --build
```

启动后浏览器打开 `http://127.0.0.1:8000` 即可使用（进入工作台可以直接体验**免大模型秒查的促销防误导体检**，也能点「打开示例」直接看完整分析报告；需用手机同局域网扫码传 App 录屏时加 `-Lan` 参数即可）。

<details>
<summary>本地源码启动方式（Windows / macOS / Linux，需 Python 3.11+ 与 Node 20+）</summary>

```powershell
# Windows PowerShell（加 -Lan 参数即可让同一 Wi-Fi 下的手机扫码传 App 录屏与长图）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend; npm install; npm run build; cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-trueintent.ps1 -Lan
```

```bash
# macOS / Linux
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install && npm run build)
PYTHONPATH=backend uvicorn trueintent.api:app --host 0.0.0.0 --port 8000
```

</details>

### 方式二：装进 Chrome / Edge 侧边栏（6 标签页全对齐，逛着页面直接抓屏开测）

在京东、天猫、Amazon 等任意商详页点一下 **「一键抓取当前页面」**，自动抓首屏截图、主图轮播与价格券标浮层；现已升级至与智能体插件/Web 端一致的 **6 大实战标签页**：

- **A/B 改稿** & **货架比价（2–6 个 SKU）**：抓页直接对比改写或跨竞品加池跑顺位轮换挑一；
- **防误导体检（免大模型）** & **定价试探（Van Westendorp / 阶梯悬崖）**：0 Token 查 5 类误导坑，或摸清心理价带与需求断崖；
- **购买链路（单链路 & 跨平台 A vs B）**：支持每点一屏「抓当前页加为下一步」、手机扫码传图、录屏自动抽帧与滚动长图切屏，A/B 独立设平台与底价账本；
- **免 Key 盲评（零外部 API Key）**：把其他标签页内容打包成防剧透提示词复制给任意 AI，贴回 JSON 后一键算 ESS 与留存漏斗（支持 `journey_funnel` 逐轮推进）。

详细安装步骤见 [`extensions/chrome-sidebar/README.md`](extensions/chrome-sidebar/README.md)。

### 方式三：作为 Skill / MCP 插件接进 Claude Code、Cursor、Antigravity 等 AI 助手

不需要打开浏览器工作台，直接把项目里的插件或 Skill 挂上，就能用日常中文直接使唤全部 24 个工具；**就算本地和后端都没有配任何外部模型 API Key，也可以直接开启零 API Key 宿主代评模式**，支持全 7 类场景（含带截图 `image_paths` 的 App 购买链路逐轮防剧透盲评）：

> **可以直接复制给 AI 助手用的指令示例：**
> - *「我截了一张淘宝/抖音购买链路长图 `long.png`，请先用 TrueIntent 自动切屏，再用零 API Key 宿主代评一步步盲测 6 位顾客，看看到底死在哪一屏。」*
> - *「我没有配置外接模型 API，请按 TrueIntent 零 API Key 宿主代评模式，用你自己的模型盲测对比这两版 2999 元空调文案并给出净买单排查报告。」*
> - *「帮我把这款 2699 元自家空调和另外 3 个竞品做一次顺位轮换货架比价，告诉我被谁抢走多少、多少人干脆不买。」*
> - *「帮我用 TrueIntent 免模型扫一下这张促销图：页面写全员无门槛 2499 免费全包，后台实际 2999 限北京旧机、高空费另计——有哪些风险？」*

- **Antigravity / Claude Code 官方插件包**：[`.agents/plugins/trueintent/`](.agents/plugins/trueintent/plugin.json)（已包含 MCP 配置、[自然语言路由 Skill](.agents/plugins/trueintent/skills/trueintent/SKILL.md) 与 [10 条诚实红线](.agents/plugins/trueintent/rules/AGENTS.md)）
- **通用独立 Skill**：[`.agents/skills/trueintent/`](.agents/skills/trueintent/SKILL.md)（可复制到全局或任意项目的 Skills 目录）

<details>
<summary>Cursor / Claude Desktop / Cherry Studio 通用 MCP JSON 配置</summary>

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

Windows 用户请将 `command` 设为 `C:\path\to\TrueIntent\.venv\Scripts\python.exe`。

</details>

---

## 怎么接模型最省事

右上角点开 **「模型连接设置」**，只用填**接口地址 + 聊天模型**就能开跑（API Key 只留在页面内存，不进数据库）：

- **本机免费跑（LM Studio / Ollama）**：点一次 **「自动检测本地模型」** 自动探测并填入；Docker 启动时接口填 `http://host.docker.internal:1234/v1`。
- **云端常见 API 一键填入**：弹窗内内置 **DeepSeek / 硅基流动 SiliconFlow / OpenAI** 快捷填入按钮，填好自己的 Key 就能用。
- **新手无需配向量模型**：把「语义向量模型」留空即可，系统自动启用 **0–100 精细直打分**（只有高阶用户需要与论文对照语义向量评分时才选填 `bge-m3` 或 `Qwen3-Embedding`；中文场景请避免 `nomic-embed-text-v1.5` 等英文偏置向量）。

---

## 为什么不直接问大模型

直接把两段文案丢给聊天模型问「哪个更容易卖」，通常会踩中四个常见盲区——TrueIntent 专门为它们做了硬隔离与兜底：

1. **防「装作看懂了」（后台规则物理隔离）**：页面文案和后台真实优惠条件分开存放，测顾客理解力时绝不把后台公式喂给 AI，避免它拿着答案装模作样给高分。
2. **防「看第一个就选第一个」（双盲对调与货架轮换）**：12 人以内让每人交换顺序评两次，更大面板每人评一次，在分群内轮换。分群顺序权重不平衡或评判不完整时只作描述。多品货架单独轮换展位。
3. **防「嘴上夸得好，实际不掏钱」（暂不购买选项 + 拒绝门控）**：允许顾客选 `none`（都不买），并在打分时识别「礼貌夸赞但明确超出预算/有顾虑」的客套拒绝，不虚高刷分。
4. **防「小样本拍脑袋」（等效参考人数 ESS 与噪声带提醒）**：几十次 AI 生成并不等于几十个独立真人投票，系统折算等效样本量并在差异不明显时明确提示「暂无法区分胜负，先改顾虑再复测」。

---

## 用真实历史数据校准

如果你手头积累了店铺真实的历史 A/B 实验数据、商品图测试结果与退单数据，可以在顶栏切换 **「真实数据校准」** 工作区：

- **分实验 / 商品 / 时间防泄漏训练**：系统确保同一场历史活动不会同时出现在训练集和测试集里；哪怕只有 20–40 组历史实验，也通过 **Grouped K-Fold OOF + 保形预测区间**给出稳健的不确定度区间，避免小样本树模型严重过拟合。
- **盯住「净成交」和「净贡献利润」而不是虚高毛支付**：导入包含退款/退货列（`refunded_orders` / `net_paid_users`）的表时，直接以扣掉退单后的 **净转化率（`net_paid_rate`）** 为目标训练，防止选出“下单猛、退货惨、算下来还亏钱”的高退单伪赢家。
- **上线前 SHA-256 冻结存证**：支持把事前预测打包并生成不可篡改的指纹；等真实上线数据回来后独立复算对比，算清楚按推荐选品每百名分配用户多赚还是少赚了多少。
- 内置一键体验演示表：[历史训练样例](examples/open-source-synthetic-business-demo.csv) · [事前待测输入](examples/synthetic-business-demo-prediction.csv) · [上线回流结果](examples/synthetic-business-demo-outcomes.csv)。

---

## 公开实证与学术研究数据

项目全部公开实证结论都坚持「能成立多少说多少，绝不夸大增益」，所有脚本可基于公开数据与本地可控环境直接复现（总索引见 [`docs/experiment-results.md`](docs/experiment-results.md) 与 [`reports/v1-public-empirical-benchmarks.md`](reports/v1-public-empirical-benchmarks.md)）。

<details>
<summary>展开查看完整 12 项公开与可控实证数据（Upworthy 决策复测、小样本 OOF、阿里 CASCADE NetCVR、Twin-2K-500、中文向量横评等）</summary>

### 1. Upworthy 决策有效性复测（Part C + Part A，v0.6.1）

> **Part C** 对 `qwen3.8-27b` 在 `exploratory.csv` 439 组留出对的 2,634 次调用做零新增调用分层重算；**Part A** 从完全隔离的 `confirmatory.csv`（4,073 组池）按 `35/35/15/15` 冻结 100 组（40 批 / 400 次零工具子代理盲测）对比多种打分方式与 TF-IDF 基线（完整报告：[`reports/v061-upworthy-decision-validity-retest.md`](reports/v061-upworthy-decision-validity-retest.md)）。

| 方法（Part A Confirmatory 盲测） | 显著合并 $z \ge 1.96$ (70) | 95% CI | 宏遗憾 (pp) | 平局率 | 总体 4,073 重加权 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **EB Oracle 理论上限** | **98.94%** | — | **0.0073** | — | **81.75%** |
| Confirmatory TF-IDF + Logistic | 62.86% | `[51.4%, 74.3%]` | **0.2811** | 0% | **52.46%** |
| Monadic 1–5 离散打分 | 57.86%（未过 50% 门） | `[48.6%, 67.1%]` | 0.3546 | **35.7%** | 47.80% |
| Monadic 0–100 精细打分 | 62.86% | `[50.7%, 73.6%]` | 0.3128 | 2.9% | 46.45% |
| **双盲对称 Pairwise（含 `neither`）** | **68.57%**（过 50% 门） | **`[58.6%, 77.9%]`** | 0.2907 | 8.6% | 48.67% |
| **双盲对称 Pairwise + 打分决平** | **67.86%** | `[57.1%, 77.9%]` | 0.2961 | 7.1% | **50.75%** |

- **结论**：双盲成对准确率为 `68.57%`，显著优于 1–5 离散打分 **`+10.71 pp`**（95% CI `[+0.71, +20.71]`），并把首位偏置降到 `49.46%`（$p=0.942$）；但**未显著超越本地 TF-IDF 基线**（CI 跨零）且 OOF 加入 AI 特征增益跨零（`[-0.000048, +0.000308]`）。因此模拟器严格定位为上线前初筛与阻力诊断，不可替代真实 A/B。

### 2. 小样本 Grouped OOF 区间覆盖（Upworthy Confirmatory，200 组 144 万曝光）

| 训练规模 | 方法 | 留出 Log Loss ↓ | 估计标准差 ↓ | ECE ↓ | 90% 区间覆盖率 | 90% 区间均宽 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **G=20** | 朴素池化均值 + 经验分位区间（基线） | **0.062244** | **0.000099** | 0.001323 | 85.8%（欠覆盖） | 0.0241 |
| **G=20** | 三切分 CatBoost + Platt | 0.065199 | 0.003377 | 0.004922 | 100%（退化为 [0,1]） | 1.0000 |
| **G=20** | `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062299 | 0.000141 | **0.001229** | **96.5%** | 0.0365 |
| **G=30** | 朴素池化均值 + 经验分位区间（基线） | **0.062292** | **0.000192** | 0.001531 | 88.0%（欠覆盖） | 0.0280 |
| **G=30** | `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062421 | 0.000362 | 0.001738 | **94.5%** | 0.0322 |
| **G=40** | 朴素池化均值 + 经验分位区间（基线） | **0.062203** | **0.000052** | **0.001131** | 86.7%（欠覆盖） | 0.0241 |
| **G=40** | `PairwiseDeltaGLM` + OOF Platt + Cross-Conformal | 0.062282 | 0.000170 | 0.001194 | **91.8%** | 0.0265 |

- **结论**：Grouped OOF + Cross-Conformal 修复了小样本预测区间退化为 `[0, 1]` 的工程问题；但在近零信号表层特征下，任何模型的点预测都不优于池化均值。

### 早期支付与后续退款预测（试验功能）

[24/72 小时时间外验证与 CSV 用法](docs/delayed-feedback.md) · [八个应用领域与五阶段验收](docs/application-readiness.md)

在独立的七个留出日中，72 小时分层预测将 14 天点击级净率平均绝对误差从 1.923 降至 1.486 个百分点。按预测选择方案的平均损失未降低。当前仅提供离线评估，不自动分配流量。下方历史基准采用不同窗口，数值不可直接比较。

### 3. 高退单真实淘宝流 NetCVR（阿里妈妈 `alimamaTech/CASCADE`，64,536 次点击）

> 毛支付率 `6.79%`，支付后退单率 **`51.10%`**，净转化率 `3.32%`（29/10 分组留出，留出集 NetCVR `1.055%`）。

| 模型（在真实 NetCVR 上评估） | Net Log Loss ↓ | Net ECE ↓ | 预测均值（真实 1.055%） |
| :--- | :---: | :---: | :---: |
| *参照：毛转化 CatBoost + Platt（目标错配）* | *0.094252* | *0.053093* | *6.364%（高估约 6×）* |
| **净转化历史均值（公平基线）** | **0.059613** | 0.005507 | 1.606% |
| 净转化 Logistic + OOF Platt（单塔） | 0.059379 | 0.004347 | 1.490% |
| 净转化 CatBoost + OOF Platt（单塔） | 0.059419 | 0.005096 | 1.565% |
| 净转化 `PairwiseDeltaGLM` + OOF Platt | 0.059528 | 0.005487 | 1.604% |
| 双塔级联 `CascadedNetCVRModel` + OOF Platt | 0.059642 | 0.004303 | 1.485% |

- **结论**：能成立的是**目标口径结论**——高退单场景用毛支付率冒充 NetCVR 会高估约 6 倍，必须以净转化为训练目标；双塔架构相对单塔与历史均值在此数据上未见统计显著增益（Bootstrap 95% CI 跨零）。

### 4. 其他公开数据集与中文工程基准速览

- **Twin-2K-500（真人 5 级分布 + 40 款商品定价）**：`BGE-M3 SSR` 在 5 级问卷分布上实现 KS `0.8378` / Wasserstein `0.3647`，但 40 款带价商品零样本相关仅 `ρ ≈ -0.10`（反证未校准零样本模拟不可直接替真实交易数据，见[报告](reports/开源案例-Twin2K500真人五级意向分布复现.md)）。
- **Upworthy + REES46 + Hillstrom RCT + UCI/OPeRA/completejourney**：概率校准与分层基线验证（见 [Upworthy 消融](reports/开源案例-Upworthy真实AB文案AI特征消融.md)、[60 组复测](reports/release-041-validation.md)、[REES46](reports/REES46-电子家电事件转化基线.md)、[Hillstrom](reports/Hillstrom-首轮评测.md)）。
- **中文向量根因诊断与 24 人 A/A 稳定性**：定位 `nomic-embed-text-v1.5` 极性塌缩（`cos=0.9468`），换用 `bge-m3` 并叠加 `hybrid_gated` 门控后通过全部对比组测试，24 人 A/A 波动降至 `0.0122`（见[根因诊断](reports/SSR-中文测量失真根因诊断.md)、[横评](reports/中文向量模型-SSR压测横评.md)、[大面板实测](reports/BGE-M3中文控制与大面板实测报告.md)）。

</details>

---

## 工具与接口速查

<details>
<summary>展开查看 24 项 MCP 工具、REST API 路由、CLI 命令、目录结构与演进路线</summary>

### 1. 全部 24 项 MCP 工具（零额外依赖 stdio 服务：`python -m trueintent.mcp_server`）

| 类别 | 工具名 | 用途 |
| :--- | :--- | :--- |
| **场景与画像（4）** | `trueintent_list_anchor_packs` | 列出 8 套中文场景锚点词典（含 `appliance_3d_zh_v1`） |
| | `trueintent_generate_personas` | 生成分层消费者画像面板（离线模板秒出 / 模型定制） |
| | `trueintent_validate_personas` | 体检画像是否预算矛盾、雷同或权重过于集中 |
| | `trueintent_ground_personas_from_logs` | 从脱敏漏斗分群 + 90 天差评/问答反演带真实痛点的画像 |
| **零 API 宿主代评（2）** | `trueintent_prepare_host_judging` | **v0.7.1 / v0.8.0**：真值隔离、随机盲测掩码（`方案甲`/`方案乙`、隐藏 `is_self`）、顺位轮换、附截图 `image_paths` 及 App 链路逐轮防剧透拆题，覆盖全 7 类场景 |
| | `trueintent_aggregate_host_judging` | **v0.7.1 / v0.8.0**：回放宿主 AI 盲评 JSON（FIFO `prompt_hash` 或逐轮状态机），输出 Kish ESS、顺位偏差、App 漏斗与 Van Westendorp 结果 |
| **移动端采集与链路（3）** | `trueintent_slice_long_screenshot` | **v0.8.0**：零大模型读取手机滚动长截图文件并按屏比 +12% 重叠自动切为 2–12 张入库步骤图 |
| | `trueintent_evaluate_app_journey` | **v0.8.0**：N 步 App 购买链路防剧透状态机（仅揭示第 `k` 步 + 前序记忆，退出即截断），输出步级留存漏斗、价格落差与劝退原话 |
| | `trueintent_compare_app_journeys` | **v0.8.0**：跨平台/跨版本双链路对照（支持各自独立平台与 `ground_truth_ledger`，输出留存曲线对比、末屏完单差值与双链路劝退诊断） |
| **四场景排雷与模拟（10）** | `trueintent_compare_shelf` | **v0.7.0**：2–6 品同屏货架比价（隐藏自家身份、顺位轮换、含 `none` 观望与惜败归因） |
| | `trueintent_scan_promo_compliance` | **v0.7.0**：促销防误导体检（0 模型 5 规则扫描 + 合规清单 + 可选隔离 AI 复核） |
| | `trueintent_test_concept_pricing` | **v0.7.0**：阶梯价格断崖（`price_ladder`）/ 四问心理价带（`van_westendorp`）/ 多概念盲测 |
| | `trueintent_audit_stimulus_comprehension` | 刺激/真值物理隔离，定量检测到手价误算与条件漏读 |
| | `trueintent_evaluate_pdp_sequence` | 详情页 2–10 图首屏留存门控 + 相邻视觉重复度体检 |
| | `trueintent_compare_offers` | 多方案对比（双盲对调顺序、早停、混合门控、读图、缓存与多模型评委团） |
| | `trueintent_followup_hesitant` | 对最犹豫的 3–5 位模拟顾客追问 1 轮假设补救方案 |
| | `trueintent_cache_status` | 查看或清理 SQLite 内容哈希缓存 |
| | `trueintent_uncertainty_calibration` | 查看等效样本量模型相关性标定状态 |
| | `trueintent_optimize_ssr_temperature` | 根据真人 5 级分布或分数搜索更佳温度参数 |
| **真实业务校准（5）** | `trueintent_import_business_data` | 导入 CSV/XLSX/JSON/Parquet 历史实验表（兼容净转化/退单/成本列）并生成 SHA-256 指纹 |
| | `trueintent_list_business_imports` | 查看已导入的数据批次 |
| | `trueintent_train_business_model` | 分组防泄漏训练（Grouped OOF + Cross-Conformal + `PairwiseDeltaGLM` / `CascadedNetCVRModel`） |
| | `trueintent_freeze_business_forecast` | 为新上线候选方案冻结不可变 SHA-256 事前预测包 |
| | `trueintent_reconcile_business_forecast` | 回流真实成交与退单数据，计算 ITT 毛/净转化与每百人净贡献利润遗憾 |

详细入参配方见 [`.agents/skills/trueintent/references/tools-v0.8.md`](.agents/skills/trueintent/references/tools-v0.8.md)。

### 2. 核心 REST API 与本地检验命令

- **移动端采集 & App 购买链路**：`POST /api/materials/slice-long` · `POST /api/materials/dedup-sequence` · `POST /api/materials/ingest-video` · `POST /api/mobile-capture/sessions` · `POST /api/journey/evaluate` · `POST /api/journey/compare`
- **零 API 宿主代评**：`POST /api/host-judging/prepare` · `POST /api/host-judging/aggregate`
- **前测场景**：`POST /api/shelf/compare` · `POST /api/compliance/scan` · `POST /api/concept-pricing/evaluate` · `POST /api/experiments`
- **感知 / PDP / 画像**：`POST /api/comprehension/audit` · `POST /api/pdp-sequence/evaluate` · `POST /api/personas/ground` · `POST /api/personas/generate` · `POST /api/personas/validate` · `POST /api/materials/upload`
- **业务建模与回流**：`POST /api/business-data/imports` · `POST /api/business-models/train` · `POST /api/business-forecasts` · `POST /api/business-forecasts/{id}/reconciliations`

```powershell
# 后端快速回归测试（221 passed）
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m pytest backend\tests -m "not slow" -q

# 前端类型检查与打包
cd frontend && npm run build
```

### 3. 目录结构与版本演进（`v0.8.0 → v1.0.0`）

```text
TrueIntent/
├── backend/trueintent/          # 核心后端引擎（journey_funnel, mobile_ingest, qr_svg, host_judging, shelf_comparison 等）及 mcp_server.py (24 工具)
├── frontend/src/                # React 19 + TypeScript 五合一工作台 & 手机扫码上传页（App, JourneyStudio, MobileCapturePage, ShelfStudio, ComplianceStudio, ConceptPricingStudio）
├── .agents/                     # 官方 Agent 插件包（v0.8.0）与独立 Skill
├── extensions/chrome-sidebar/   # Chrome / Edge Manifest V3 6 标签页全场景侧边栏扩展 (v0.8.0)
├── scripts/ & examples/         # 一键启动脚本（含 -Lan 手机扫码连传）、公开实证复现脚本与演示样本数据
└── docs/ & reports/             # 研发记录、实证总索引与详细评测报告
```

- **`v0.8.0`（当前版本）**：新增 **App 购买链路排雷（`journey_funnel`）与手机扫码快传闭环**：零外部依赖纯 Python QR SVG、局域网 `-Lan` 启动开关、前端 `<video>`/`<canvas>` 本地拆帧 + 感知视觉关键帧去重、滚动长截图自动切屏、N 步防剧透漏斗状态机与价格落差曲线、跨平台双链路 A/B 对比；同时升级 `host_agent_zero_api` 逐轮防剧透与本地截图看图，并将 **Chrome / Edge 侧边栏同步升级为 6 标签页全场景（与智能体插件完全对齐）**。
- **`v0.7.1`**：新增**零 API Key 宿主代评模式**（`trueintent_prepare_host_judging` + `trueintent_aggregate_host_judging` 及 `POST /api/host-judging/*`），支持 Codex、Claude Code、Antigravity 等宿主 AI 免配外置大模型接口即可完成盲测并发回精确统计汇总。
- **`v0.7.0`**：完成面向业务易用性的**四合一场景工作台**（两两盲测筛稿、竞品货架比价、免模型促销防误导体检、新品阶梯定价/Van Westendorp/多概念 PK）、Chrome 扩展 3 标签页改版，以及大白话 Skill/文档升级。
- **`v0.6.1`**：补齐朴素基线并修正公开实证表述，真值隔离默认自动触发。
- **正式 `v1.0.0` 门槛**：需在真实业务环境中完成 **15–25 组 SHA-256 事前锁档的前瞻随机 A/B 对账**并验证真实 NetCVR 与净贡献利润遗憾改善，方晋升 `prospectively_validated`。

</details>

---

## 许可协议与商业授权

- 本仓库源码采用 [**PolyForm Noncommercial License 1.0.0**](LICENSE)（非商用源码开放协议，详见 [`NOTICE`](NOTICE)）：
  - ✅ **免费允许**：个人学习、科研学术研究、非营利组织与教育机构使用、技术交流与提交 Issue/PR；
  - ❌ **未经授权禁止商用**：任何商业用途（包括但不限于企业内部生产使用、打包售卖、付费 SaaS / 插件托管、商业项目交付等）均须事先获得作者书面商业授权。
- **商业授权联系邮箱**：`suncityldp@icloud.com`
- `data/` 目录默认在 `.gitignore` 中忽略，**本仓库不随源码再分发任何第三方受限原始数据集**；
- 获授权用于企业真实业务数据时，请务必在本地隔离环境部署，并遵守 [`CONTRIBUTING.md`](CONTRIBUTING.md) 中的数据脱敏与防泄漏规范。

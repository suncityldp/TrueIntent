---
name: trueintent
description: >-
  Use TrueIntent (v0.9.0) across 24 MCP tools to screen e-commerce offers and
  mobile App purchase journeys before launch—supporting Mobile App Purchase Journey
  Funnel (long-screenshot slicing, keyframe dedup, phone QR upload, N-step
  anti-spoiler funnel & cross-platform comparison), Zero-API-Key Host-Agent Blind
  Judging (Codex / Claude Code / Antigravity without any local model or external
  API key), A/B offer screening, competitor shelf comparison, zero-LLM promo
  compliance check, concept/pricing probes, PDP media audits, What-if follow-ups,
  and NetCVR calibration.
---

# TrueIntent 使用与调度指南（v0.9.0 · 移动端 App 购买链路 & 零外部 Key 宿主代评）

当用户需要验证 **App 端多步购买链路**（或对比两个不同平台下单录屏）、商品页面、促销文案、定价或详情页素材时，使用本技能调用 TrueIntent 的 **24 个零依赖 MCP 工具**。

## 0. 零本地模型 / 零 API Key 宿主代评模式（Codex / Claude Code 必读）

如果用户**没有**提供本地推理服务（LM Studio / Ollama）也没有配置云端 `provider`（OpenAI / DeepSeek / 硅基流动 API Key），**不要卡住、不要让用户去配环境**——直接启用 **「宿主代评三步闭环」**，用你自己的模型完成全部消费模拟：

1. **出题（真值隔离 + 盲测顺位打乱）**：调用 `trueintent_prepare_host_judging`
   - 传入 `scenario`（`ab_compare` / `shelf_compare` / `concept_pricing` / `comprehension_audit` / `promo_compliance` / `followup_hesitant` / **`journey_funnel`**）和对应 `payload`；
   - **不用传 `provider`**，若用户未提供 `personas` 也可**直接省略 `personas`**（可设 `persona_count=6..12`，系统会自动离线生成分层消费者画像）；
   - Engine 自动隐藏 `is_self`、真实 A/B 标签与 `ground_truth_ledger`，并在有上传截图或长图切片时于每条任务附带 `image_paths` 本地图片路径，供宿主模型直接看图盲评；
   - **App 多步链路 `journey_funnel` 严格采用「逐轮防剧透协议」**：每次只下发当前第 `k` 步任务，调用 `trueintent_aggregate_host_judging` 回传后，若返回 `round_status="next_step_required"` 再继续下一轮（系统已自动过滤上一轮退出者并带入留存者心智记忆），直至 `round_status="completed"`。
2. **答题（严格按画像独立盲评）**：由你自身模型扮演每条 `task.prompt["消费者"]`
   - 若任务包含 `image_paths`，先看对应的本地截图文件再作答；
   - 优先分批委托给**无工具/只读、无后台真相上下文的子代理**独立作答，最大限度防止跨题记忆串味；单上下文作答时每题务必严格隔离；
   - **绝对禁止**将 `is_self`、后台底价公式、`方案甲/乙` 真实对应关系或后续步骤提前透露进作答推理中，严格输出符合 `expected_response_schema` 的 JSON。
3. **算账（精确统计聚合）**：调用 `trueintent_aggregate_host_judging`
   - 传回 `packet_id` 与 `judgments: [{"task_id": "T001", "response": {...}}, ...]`（同时标注你的 `host_model` 名称）；
   - TrueIntent 引擎负责精准计算加权选择份额、Kish 有效样本量（ESS）、二项分布位置偏置审计、Van Westendorp 心理价带（`PMC`/`PME`/`OPP`/`IDP`）、App 步级留存漏斗与心理涨价落差，并在 `ab_compare` / `journey_funnel` 时持久化结果。

> **若用户已提供了本地或云端 `provider`**：直接调用对应场景的单步工具（`trueintent_evaluate_app_journey` / `trueintent_compare_app_journeys` / `trueintent_compare_offers` / `trueintent_compare_shelf` / `trueintent_test_concept_pricing` / `trueintent_audit_stimulus_comprehension` / `trueintent_followup_hesitant`）即可；**促销合规规则扫描**（`trueintent_scan_promo_compliance`）与**长截图自动切屏**（`trueintent_slice_long_screenshot`）更是完全 0 大模型调用。

## 1. 用户怎么说 → 自动选哪个工具（自然语言路由表）

| 用户常见需求 / 提问方式 | 无外部 `provider`（宿主代评模式） | 已配置 `provider`（外部/本地模型模式） |
| :--- | :--- | :--- |
| 「App 里从首屏→领券→选SKU→结算长流程在哪步劝退？」 | （若传了长截图先调 `trueintent_slice_long_screenshot`）→ 逐轮 `trueintent_prepare_host_judging` (`scenario="journey_funnel"`) ⇄ `aggregate` | `trueintent_slice_long_screenshot`（可选）→ `trueintent_generate_personas` → `trueintent_evaluate_app_journey` |
| 「对比两个不同平台（如抖音 vs 淘宝）的下单录屏/链路？」 | 分别对两条链路逐轮运行 `journey_funnel` 宿主代评并对比各步留存与价格落差 | `trueintent_generate_personas` → `trueintent_compare_app_journeys`（各自独立 `app_platform` 与 `ground_truth_ledger`） |
| 「这两版标题 / 海报 / 详情页文案哪个更好？」 | `trueintent_prepare_host_judging` (`scenario="ab_compare"`) → 盲评 → `aggregate` | `trueintent_generate_personas` → `trueintent_compare_offers` (`counterbalanced_pairwise`) |
| 「把我家商品和 2–5 个竞品放一起比，谁能赢、为啥流失？」 | `trueintent_prepare_host_judging` (`scenario="shelf_compare"`) → 盲评 → `aggregate` | `trueintent_generate_personas` → `trueintent_compare_shelf` |
| 「帮我查查这张促销图 / 文案有没有误导坑？」 | `trueintent_scan_promo_compliance`（默认 0 模型秒出；需顾客试读则 `prepare` `promo_compliance`） | `trueintent_scan_promo_compliance`（可选 `run_llm_audit=true`） |
| 「新品卖哪档价格合适？心理价带多少？多个概念选哪个？」 | `trueintent_prepare_host_judging` (`scenario="concept_pricing"`) → 盲评 → `aggregate` | `trueintent_generate_personas` → `trueintent_test_concept_pricing` |
| 「为什么还是有人不买？补一个退换/免安装承诺呢？」 | `trueintent_prepare_host_judging` (`scenario="followup_hesitant"`, 传 `experiment_id` + `question`) → 盲评 → `aggregate` | `trueintent_followup_hesitant` |
| 「前几张主图顺序合不合理？有重复图吗？」 | `trueintent_evaluate_pdp_sequence`（非模拟规则/视觉检查可直接跑） | `trueintent_evaluate_pdp_sequence` |
| 「有历史 A/B 实验和退单数据，怎么校准真实净成交？」 | `trueintent_import_business_data` → `train_business_model` → `freeze` → `reconcile`（全离线本地统计模型） | 同左（全离线本地训练，不依赖外部大模型） |

## 2. 大白话结果汇报规范（必守 10 条科学诚实红线）

向用户汇报结果时，请用业务大白话分三段输出，同时严格守住项目内建的 **10 条科学诚实红线**（`plugins/trueintent/rules/AGENTS.md`）：

1. **一句话结论与建议动作**
   - 直接说清「App 第几步流失最猛 / 心理涨价落差最大 / 哪版相对更稳 / 触犯几级合规风险 / 建议下一步怎么改」。
2. **最值得马上改的 2–3 个问题（附真实证据）**
   - App 购买链路：引用 `top_dropoff_step`、`max_price_shock_step`、高频 `friction_tags` 及模拟顾客在该步的退出原话；
   - 文案或货架对比：引用挑刺顾客最集中的顾虑、被哪家竞品抢走、或追问后改口原因；
   - 合规体检：列出触发规则与**不编造新价格/新补贴**的披露核对清单；
   - 理解审计：必须报告 `price_unknown_rate`、`price_optimism_bias` 与 `condition_miss_rate`。
3. **诚实边界与可信度提示（用通俗中文表达）**
   - **宿主代评说明（第 9 / 10 条红线）**：若本次使用 `host_agent_zero_api` 模式，必须明确告知由宿主智能体自身模型完成评判，报告完成任务数 `submitted_tasks / total_tasks` 及任何 `missing_task_ids`，并如实提醒单会话串行/跨轮作答可能存在的记忆串味风险（vs 无状态独立子代理）。
   - **等效独立样本与波动带**：报告「参考有效样本量约 X 位独立顾客（ESS）」及配对误差；若差异落入随机波动带（`noisy_indeterminate`），提示「暂难区分赢家，先修上述顾虑后再复测」。
   - **公平性检查**：成对或货架比价必报 `position_bias_audit`（首位偏置检验）；货架比价必报「暂不购买率（`no_buy_share`）」。
   - **严禁越界承诺**：绝不把未校准模拟份额、`terminal_completion_share`、`choice_share`、`exploratory_revenue_index` 或概念得分说成真实 CVR/GMV/市场份额；绝不把规则扫描说成正式法务认证；Van Westendorp / 阶梯定价属模拟人群 WTP 初筛；净转化 `NetCVR` 不同于毛支付率，未过真实前瞻 A/B 对账前不得自称 `prospectively_validated`。

## 3. 6 句可直接复制的日常实战指令

1. **App 多步链路防剧透排雷**：「我截了手机淘宝/抖音下单链路的长图 `long.png`，请先用 TrueIntent 自动切屏，再用零 API 宿主代评一步步盲测 6 位顾客，看看到底死在领券弹窗、选 SKU 还是结算页。」
2. **零 API Key 两版文案盲测**：「本地没装模型也没配 API Key，直接用 TrueIntent 的宿主代评模式，找 6 个空调潜在买家盲测对比这两版 2999 元空调文案，告诉我哪个更稳、主要卡在哪。」
3. **零 API Key 货架抢客排查**：「用 TrueIntent 宿主代评把我家 2699 元空调和 3 个竞品放同一货架盲测比价，看看会被谁抢走顾客、多少人不买。」
4. **免模型促销合规秒查**：「用 TrueIntent 扫一下这张促销图：页面写‘全员无门槛 2499、免费全包’，后台实际要 2999 且限地区旧机、高空费另计——列出误导风险和核对清单。」
5. **零 API Key 新品测款定价**：「用 TrueIntent 宿主代评对这款 16 分贝超静音新风空调先测一轮 2199 / 2599 / 2999 / 3499 阶梯价，再测一次 Van Westendorp 心理价带。」
6. **真实数据净转化校准**：「把这份含退单率的历史实验 CSV 导入 TrueIntent，按实验分组训练净转化（`net_paid_rate`）校准模型并冻结预测包。」

## 4. 工具与参数完整参考

- 快速命令行启动零依赖 MCP Server：`PYTHONPATH=backend python -m trueintent.mcp_server`
- 启动桌面+手机扫码局域网上传工作台：`.\scripts\start-trueintent.ps1 -Lan`
- [v0.9 逐屏预检和宿主示例](references/journey-v0.9.md)。每轮只转交单个角色的 copy_tasks 条目与本题脱敏附件，单独新建会话。完整素材、未来步骤、账本和任务清单只留在调度端。
- 24 项 MCP 工具的基础入参与配方见[references/tools-v0.8.md](references/tools-v0.8.md)（历史版本保留于 [references/tools-v0.7.md](references/tools-v0.7.md) 与 [references/tools-v0.6.md](references/tools-v0.6.md)）

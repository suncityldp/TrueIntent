---
name: trueintent
description: >-
  Use TrueIntent (v0.7.0) to screen e-commerce offers before launch across four
  everyday scenarios: two-copy/poster blind A/B testing, multi-item competitor
  shelf comparison, zero-LLM promo anti-misleading compliance checks, and new
  concept/pricing probes—plus PDP media sequence checks, follow-up probes on
  hesitant shoppers, and real conversion/NetCVR calibration via 19 MCP tools.
---

# TrueIntent 使用与调度指南（v0.7.0 · 易用优先）

当用户需要验证商品页面、促销文案、定价或详情页素材时，使用本技能调用 TrueIntent 的 19 个 MCP 工具。**核心原则：替用户自动配好技术参数，用大白话汇报结论与证据，绝不向业务人员抛出一堆术语选项。**

## 1. 用户怎么说 → 自动选哪个工具（自然语言路由表）

| 用户常见需求 / 提问方式 | 自动调用工具组合 | 默认为你填好的稳妥参数（别反问用户） |
| :--- | :--- | :--- |
| 「这两版标题 / 海报 / 详情页文案哪个更好？」 | `trueintent_generate_personas` → `trueintent_compare_offers` | 2 方案默认 `evaluation_protocol="counterbalanced_pairwise"`（双盲对调顺序防偏心）、`isolate_ground_truth=True`、`early_stopping=True`；未指定向量模型时 `scoring_mode="direct_likert"` |
| 「把我家商品和 2–5 个竞品放一起比，谁能赢、为啥流失？」 | `trueintent_generate_personas` → `trueintent_compare_shelf` | 隐藏 `is_self` 与内部 ID，开启 `randomize_shelf_order=True`（顺位轮换），保留 `"none"` 暂不购买逃生项 |
| 「帮我查查这张促销图 / 文案有没有误导坑、会不会被投诉？」 | `trueintent_scan_promo_compliance` | 默认先跑零大模型调用的 5 规则扫描（`run_llm_audit=False`）；仅当用户要求「再让 AI 顾客试读核对一遍」且已配模型时设 `run_llm_audit=True` |
| 「这个新品卖 2199 / 2599 / 2999 合适吗？心理可接受价位多少？几个卖点方向选哪个？」 | `trueintent_generate_personas` → `trueintent_test_concept_pricing` | 问阶梯价格选 `price_ladder`；问心理价位区间选 `van_westendorp`；比较 2–6 个新品概念选 `concept_compare` |
| 「前几张主图顺序合不合理？有没有重复啰嗦或首屏就跳走？」 | `trueintent_evaluate_pdp_sequence` | 检查前 3 槽实证材料与相邻视觉余弦冗余（默认阈值 `0.88`） |
| 「为什么还是有人不买？如果补一个无理由退换/免安装能不能挽回？」 | `trueintent_followup_hesitant` | 对分数最低的 3–5 位犹豫顾客追问 1 轮（改写时严禁捏造未提供的价格或补贴） |
| 「我有历史 A/B 实验和退单数据，怎么校准真实净成交和利润？」 | `trueintent_import_business_data` → `trueintent_train_business_model` → `trueintent_freeze_business_forecast` → `trueintent_reconcile_business_forecast` | 默认 `strategy="oof_adaptive"`，存在退单/净支付列时 `target="net_paid_rate"`，按 `experiment`/`sku`/`time` 分组留出 |

> **选型防呆原则**：如果用户只给了商品和预算，直接用 `trueintent_generate_personas`（离线模板 `use_llm=False` 秒生成 6–12 人）即可开工；如果有脱敏埋点漏斗和 90 天差评/问答，优先用 `trueintent_ground_personas_from_logs`；中文场景严禁使用英文偏置向量（如 `nomic-embed-text-v1.5`），无 `bge-m3` / `Qwen3-Embedding` 时直接留空走 `direct_likert`。

## 2. 大白话结果汇报规范（必守）

向用户汇报结果时，请按以下三段式输出——少堆术语，但严格守住项目内建的 **8 条科学诚实红线**（`plugins/trueintent/rules/AGENTS.md`）：

1. **一句话结论与建议动作**
   - 直接说清楚「哪版相对更稳 / 哪条文案触犯了几级风险 / 价格断崖出现在哪一档 / 建议下一步怎么改」，并说明本次使用的是哪类模拟（探索性初筛 / 确定性规则排查）。
2. **最值得马上改的 2–3 个问题（附真实证据）**
   - 文案或货架对比：引用挑刺顾客最集中的顾虑、被哪家竞品抢走、或追问后逆转的原因；
   - 合规体检：列出触发的具体规则证据，并给出**不编造新价格/新补贴**的合规披露核对清单；
   - 理解审计：必须报告「算不出真实到手价比例（`price_unknown_rate`）」「误以为更便宜比例（`price_optimism_bias`）」与「漏看前置条件比例（`condition_miss_rate`）」。
3. **诚实边界与可信度提示（用通俗中文表达）**
   - **等效独立样本与误差**：用大白话报告「参考有效样本量约 X 位独立顾客（ESS）」以及配对标准误；如果差异落入随机波动带（`noisy_indeterminate`），明确提醒「现在下赢家结论还太早，先把上述顾虑改掉再复测」。
   - **公平性检查**：使用两两盲测或货架对比时，汇报 `position_bias_audit`（是否出现排在首位占便宜的偏置）以及早停决定（`fast_high_confidence` / `futility_equivalent` / `completed`）；货架比价同时汇报「暂不购买率（`no_buy_share`）」。
   - **严禁越界承诺**：
     - 绝不把未校准模拟份额、`choice_share`、`exploratory_revenue_index` 或概念得分说成真实点击率、成交率（CVR）、GMV 或市场份额；
     - 绝不把 `promo_compliance` 规则扫描说成正式法务认证；
     - 说明 Van Westendorp / 阶梯定价属于「模拟人群支付意愿初筛」，不替代真实价格弹性实验；
     - 说明净转化（`NetCVR`）与毛支付不同，未通过真实前瞻 A/B 对账前不得自称 `prospectively_validated`。

## 3. 5 句可直接复制的日常实战指令

1. **两版文案盲测**：「用 TrueIntent 模拟 6 个空调潜在买家，盲测对比这两版 2999 元一级能效空调文案，告诉我哪个顾虑更少、大概率卡在什么地方。」
2. **货架抢客排查**：「把我家这款 2699 元空调和另外 3 款竞品放同一货架比价，顺位打乱，看看会被谁抢走顾客、有多少人干脆都不买。」
3. **促销合规秒查**：「用 TrueIntent 检查这张图写‘全员无门槛 2499、免费全包’，但后台真实要 2999 且限地区旧机、高空费另计——帮我扫一遍有什么误导风险，输出防客诉核对清单。」
4. **新品价格摸底**：「先对我们这款 16 分贝超静音新风空调做一次阶梯定价试探（2199 / 2599 / 2999 / 3499）再跑一次 Van Westendorp 心理价带，看看涨到哪一档开始掉单。」
5. **真实数据校准**：「把这份包含退单率的历史实验 CSV 导入 TrueIntent，按实验分组训练净转化（`net_paid_rate`）校准模型并冻结预测包。」

## 4. 工具与参数完整参考

- 快速命令行启动零依赖 MCP Server：`PYTHONPATH=backend python -m trueintent.mcp_server`
- 完整 19 项 MCP 工具入参及示例配方：[references/tools-v0.7.md](references/tools-v0.7.md)（历史 16 工具版本保留于 [references/tools-v0.6.md](references/tools-v0.6.md)）

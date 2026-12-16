# 电商实验与校准

## 电商工具选择

| 用户常见需求 / 提问方式 | 无外部 `provider`（宿主代评模式） | 已配置 `provider`（外部/本地模型模式） |
| :--- | :--- | :--- |
| 「App 里从首屏→领券→选SKU→结算长流程在哪步劝退？」 | （若传了长截图先调 `trueintent_slice_long_screenshot`）→ 逐轮 `trueintent_prepare_host_judging` (`scenario="journey_funnel"`) ⇄ `aggregate` | `trueintent_slice_long_screenshot`（可选）→ `trueintent_generate_personas` → `trueintent_evaluate_app_journey` |
| 「对比两个不同平台（如抖音 vs 淘宝）的下单录屏/链路？」 | 按相同角色分别逐轮代评，保留两版独立记忆，跨平台结果标记为探索性比较 | `trueintent_generate_personas` → `trueintent_compare_app_journeys`（各自独立 `app_platform` 与 `ground_truth_ledger`） |
| 「这两版标题 / 海报 / 详情页文案哪个更好？」 | `trueintent_prepare_host_judging` (`scenario="ab_compare"`) → 盲评 → `aggregate` | `trueintent_generate_personas` → `trueintent_compare_offers` (`counterbalanced_pairwise`) |
| 「把我家商品和 2–5 个竞品放一起比，谁能赢、为啥流失？」 | `trueintent_prepare_host_judging` (`scenario="shelf_compare"`) → 盲评 → `aggregate` | `trueintent_generate_personas` → `trueintent_compare_shelf` |
| 「帮我查查这张促销图 / 文案有没有误导坑？」 | `trueintent_scan_promo_compliance`（默认 0 模型秒出；需顾客试读则 `prepare` `promo_compliance`） | `trueintent_scan_promo_compliance`（可选 `run_llm_audit=true`） |
| 「新品卖哪档价格合适？心理价带多少？多个概念选哪个？」 | `trueintent_prepare_host_judging` (`scenario="concept_pricing"`) → 盲评 → `aggregate` | `trueintent_generate_personas` → `trueintent_test_concept_pricing` |
| 「为什么还是有人不买？补一个退换/免安装承诺呢？」 | `trueintent_prepare_host_judging` (`scenario="followup_hesitant"`, 传 `experiment_id` + `question`) → 盲评 → `aggregate` | `trueintent_followup_hesitant` |
| 「前几张主图顺序合不合理？有重复图吗？」 | `trueintent_evaluate_pdp_sequence`（非模拟规则/视觉检查可直接跑） | `trueintent_evaluate_pdp_sequence` |
| 「有历史 A/B 实验和退单数据，怎么校准真实净成交？」 | `trueintent_import_business_data` → `train_business_model` → `freeze` → `reconcile`（全离线本地统计模型） | 同左（全离线本地训练，不依赖外部大模型） |

## 电商场景示例

1. **App 多步链路防剧透排雷**：「我截了手机淘宝/抖音下单链路的长图 `long.png`，请先用 TrueIntent 自动切屏，再用零 API 宿主代评一步步盲测 6 位顾客，看看到底死在领券弹窗、选 SKU 还是结算页。」
2. **零 API Key 两版文案盲测**：「本地没装模型也没配 API Key，直接用 TrueIntent 的宿主代评模式，找 6 个空调潜在买家盲测对比这两版 2999 元空调文案，告诉我哪个更稳、主要卡在哪。」
3. **零 API Key 货架抢客排查**：「用 TrueIntent 宿主代评把我家 2699 元空调和 3 个竞品放同一货架盲测比价，看看会被谁抢走顾客、多少人不买。」
4. **免模型促销合规秒查**：「用 TrueIntent 扫一下这张促销图：页面写‘全员无门槛 2499、免费全包’，后台实际要 2999 且限地区旧机、高空费另计——列出误导风险和核对清单。」
5. **零 API Key 新品测款定价**：「用 TrueIntent 宿主代评对这款 16 分贝超静音新风空调先测一轮 2199 / 2599 / 2999 / 3499 阶梯价，再测一次 Van Westendorp 心理价带。」
6. **真实数据净转化校准**：「把这份含退单率的历史实验 CSV 导入 TrueIntent，按实验分组训练净转化（`net_paid_rate`）校准模型并冻结预测包。」

# 一张价签，分别核对哪些顾客能买到

从首页或免模型快扫进入 **分人群核价**。整个核查在当前 TrueIntent 服务上完成，不依赖模型、平台登录或联网查价。服务不保存本次材料，关闭弹窗后本页暂留输入。刷新页面前请导出需要保留的记录。

## 复现一笔 200 元的差额

点 **试用会员价案例**，也可通过 **导入记录重算** 选择[模拟记录](../examples/offer-check/demo.json)。

> 普通价 2999 元；会员价 2499 元；会员且领券到手价 2299 元

选「会员 · 已领券 · 未交旧」。符合三档报价，最低承诺 2,299 元，模拟收银 2,499 元，多付 200 元。改选「已交旧」后，同样的会员和券才有 2,299 元的收银记录。这两张凭证给出了复现步骤，原因仍需核对促销规则。旧机有价值，少付的现金不能直接算作净收益。

![桌面核查示例](../reports/offer-check/browser/desktop.png)

### 用自己的数据核查

1. 点 **录入实价**。粘贴同一商品的完整价格段，点 **先看要核哪些人**。一档一行或用分号分隔，限定词和金额放在一起。预览只解释承诺。
2. 填写同款范围和核查时间。每个资格组合填同商品、同活动、同数量和服务的一次性收银总额、脱敏凭证编号及取证时间。出现第一条凭证后锁定范围。当一项资格不确定时，不能把它填成「未满足」。该行先留空。只掌握一张凭证也可核对。
3. 对照原始凭证，确认相应资格及范围后点 **核对宣传价与实付**。修改金额、编号或时间会要求重新确认。付得更少算未见低报。未向该组报价、缺凭证和实付冲突会分列。
4. **如果活动要兑现原价**，下载[收银复核单](../reports/offer-check/browser/checklist.txt)。按组复现差额，修复规则后另取凭证，再次核查。复核单保留其他组已取得的更低价格。系统不会自动改收银、退款或发布商品。
5. **如果确认收银配置正确**，核实名额、时段和活动承诺后再考虑改价签。仅在原有报价人群都有有效实付时才生成建议。替换价格段时保留商品、时段、服务等说明。点 **复检改稿**，新增、删除人群或任一组价格不等于实付都无法通过。[查看复检示例](../reports/offer-check/browser/revision.png)
6. **导出核价记录** 保存最近提交的原始请求和报告。**导入记录重算** 忽略文件内的报告，只按请求重新计算。请妥善保管脱敏文件，合成示例只供练习。导入不会鉴定凭证真伪。

## 接口与智能体

| 用途 | HTTP POST | MCP 的 trueintent_scan_promo_compliance |
| --- | --- | --- |
| 预览 | `/api/compliance/offer-check/preview` | 只传 `copy_text` |
| 实付核对、改稿复检 | `/api/compliance/offer-check` | 传 `offer_version=1` 的完整请求 |
| 常规促销扫描 | `/api/compliance/scan` | 继续使用 `scan_version=2` |

核价请求取[示例文件](../examples/offer-check/demo.json)的 `request` 字段。预览与核价不会写入历史记录。接口的核价依据沿用 v2 的 Scope 和 Evidence。示例中的时间、范围、实付均为合成值。接真实数据时从业务源提供独立记录，不能给示例改标记充当实付。

| 字段 | 约束 |
| --- | --- |
| copy_text、candidate_copy | 前者必填，后者可选，各最多 4000 个字符。1 至 24 档人民币一次性总价，单行最多 16 档。 |
| scope | platform、shop、product_id、sku_id、specs、quantity、region、channel、service、period 和 CNY。公共范围不设置 eligibility。 |
| source_ref、observed_at | 脱敏页面编号和带时区的核查时间。不要传带查询参数的网址、密钥或个人信息。 |
| synthetic | 请求和每条观察均须明确是否模拟，禁止混用。 |
| observations | 最多 64 条。每条含 profile、synthetic、proof。三位 0/1 依次表示会员、已领券、已交旧，110 即会员已领券未交旧。 |
| proof | scope 与公共范围一致，另填 eligibility 等于 profile。提供独立 source_ref、唯一 evidence_id、observed_at、已确认的 review_state=confirmed、price_basis=total、整数分 amount_fen。支持 verified_checkout、verified_receipt、settlement_event。可传 original_source_ref 和 valid_until。 |
| 输出 | clauses 和 promised_by_profile 解释承诺。rows 逐组列原文适用价、实付、差额、来源与可比较情形。affected 只含已证实正差额，worst_gap_fen 是已知最大值。missing 和 problems 说明补证要求。repair 是建议，candidate 是当前稿件复检结果。 |

核查时点早于取证或已过期、与宣传页同源、跨人群复用来源、同一资格实付冲突、凭证待确认时，该组不作通过结论。额外强制条件、补贴上限、单独服务明细、分期与定金等超出核价模型，交给「优惠与实际支出」或人工复核。活动期文字只做同范围匹配，时间有效性按提交的时间和凭证有效期判断。开放文本存在歧义，先检查解析结果与原始文案是否一致。

多档重叠按该组可以取得的最低明示总价核查。「普通价」视为公开基础价，专门面向非会员时写明「非会员」。含“且”“或”的混合条件请用括号分组。只有相同现金总额且所有组合都匹配，建议稿才会合并价档。程序枚举三个资格维度的 27 种限定方式，优先最少价档，再选限定词更少的表达。建议稿重新解析后必须逐组等于已核实实付。

[独立对照和回归证据](../reports/offer-check/review.md) · [原始评分规约](offer-metrics.md)

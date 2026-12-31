# TrueIntent 0.9.2 操作与数据契约

[安装、迁移及回退](v092-migration.md) · [逐屏协议和特征字典](v092-journey.md) · [活动与资金事件](v092-campaign.md) · [现场验收](v092-field.md) · [运行记录](../reports/v092/acceptance.md)

## 从商品页开始

1. 在扩展管理页加载 [chrome-sidebar](../extensions/chrome-sidebar)。只在已获授权的当前页点击采集。打开优惠或规格层后补采，切到目标款再确认。适配器记录已看见的组合，登录遮罩、切换尚未同步、虚拟列表或未展开的层需要补采。不同套餐、配件、赠品和缺货不参与同款比价。矩阵供事后检查，不能填入此前的盲测。
2. 在侧栏或工作台“免模型快扫”填入公开文字。没有独立凭证也可以扫。把导出的侧栏 JSON 导入工作台可按同一输入重算。换商品、地区、优惠、会员或服务后重新确认范围。旧草稿缺少来源时按待核处理。
3. 新请求使用 `POST /api/compliance/scan` 的 `scan_version=2`。最小请求如下。结果 `verification_state=unverified`、`verified_price_fen=null`，宣传候选 249900 分。

```json
{"scan_version":2,"source_ref":"page-1","observed_at":"2026-05-01T12:00:00+08:00","visible_stimulus":{"display_title":"空调到手价 ¥2,499"}}
```

4. 完整 scope 使用 platform、shop、product_id、sku_id、specs、quantity、region、channel、eligibility、service、currency、period。quantity 为正整数，其余为明确字符串。未知项不会匹配。evidence 使用同范围，附独立依据的 evidence_id、source_ref、source_kind、observed_at、review_state、amount_fen、price_basis、mandatory_conditions，必要时记录 original_source_ref 和 valid_until。凭证时间不得晚于分析时点。来源链重命名不能使同图 OCR 或抄录成为独立依据。凭证真实性仍需人在受控环境核对。
5. `rule_based` 表示按规则推算，`verified` 表示已核实，`conflict` 要求复查两值，`unknown_scope` 需补范围。B 稿中的新承诺必须有事实依据。修改后重扫，服务费和价格差分别列出。同一服务问题保留多条命中标签。

## 从活动价算到实际支出

打开工作台“优惠与实际支出”，手填单件商品或导入[空调订单](../examples/v092/air-conditioner.json)。高级编辑区可批量编辑多行商品、规则和凭证。输入金额用整数分，费率用基点。金额在界面以元展示，JSON 中以分记录。以下命令从仓库根目录调用同一后端。

```bash
curl -fsS -H 'Content-Type: application/json' --data-binary @examples/v092/air-conditioner.json http://127.0.0.1:8000/api/promotions/quote
```

- 传 `quote_version=2` 和 `currency=CNY`。每行 line_id、sku_id、quantity、unit_promo_fen 必填。rule_id 唯一，source_ref 指向核实过的规则原文，applies_to 列出对应商品行。eligibility 填 true、false 或 null。stage 先 discount 再 policy。after 只规定顺序，requires 还要求前项命中。selected 按互斥组指定选择，allowed_combinations 为允许命中的规则 ID 列表集合。最多输出 64 个可行情景，搜索保护上限为 4096 个组合。incomplete_scenarios 不能用来给出完整上下界。
- fixed 一次扣 amount_fen。step 按 step_every_fen 算次数，可设 max_times、threshold_fen、first_discount_fen。rate 使用 rate_bps。threshold_basis 默认 promo_base，rate_basis 默认 balance。需要余额顺序而未声明时返回 ambiguous_order。按规则半入到分，再取 cap_fen 及余额，整数比例分摊后多出的分优先给余数大的行，同余按 sku_id、line_id 排序。跨店需要 needs_basket 和已确认的 basket_complete。
- [2026 年家电模板依据](https://www.mofcom.gov.cn/zwgk/zcfb/art/2025/art_fca1a108eea64d0a858c6d6136455d45.html)对应商办流通函 2025 年第 469 号。选择 `policy=cn-appliance-2026` 时要求明确地区列表、当地活动时间与资格、剩余名额，限定合格家电和每类一件。用券后余额的 1500 基点，封顶 150000 分。未确认单件时要求先选定。年份按上海时区判断，其他活动按带时区的 [starts_at, ends_at) 判断。地方细则和身份资格须另行核实。示例只演示给定 15% 规则。
- flows 每笔需唯一 event_id、order_line_id、payer、payee、kind、amount_fen、status 及依据。included_in 为 checkout 或 prior 表示已在相应口径入账，不再叠加。deposit 已付定金从本次扣回、累计加回。asset_credit 有依据且已确认才抵现，asset_income 单列。service_now 计当场，service_later 的确定费用计累计，条件未确认时列 conditional_costs。rebate 仅 received 扣实际净现金。card、coupon、points 保留条款和面额。merchant_receivable 区分已到账和应收，完整贡献用活动结算。后返与抵扣不应重复录入。
- 示例 4000 减 400 后补 540，今天付 3060。宣传即付 2960，宣传落差 100，预算 3000 的缺口 60。另付钻孔 120 后累计 3180。签收后可能得到的 100 元卡不抵现金。取消补贴后今天付 3600。切换未知可分别查看两个情景。独立凭证差一分即 settlement_conflict，保留规则与凭证值。历史不带版本的报价按 structured-promotion-v1 原输入顺序重放。

## 本地识别和盲测

在逐屏素材的“查看大图、遮挡与证据框”里拖选私密区域。确认遮挡会使旧图和关联可回放内容失效，多个区域建议一次提交。检查派生图，输入原图像素对应的视口高度与原点，再勾选本地识别。识别框文本失焦后提交修订，可手动关联利益框和条件框，恢复上一版文字。自然看图、读屏辅助及 OCR 审计各自隔离。模拟误读不能作为真实用户比例。

| 路径 | 处理 |
|---|---|
| GET /api/materials/ocr-local/status | 服务端 CPU 能力、引擎和三个模型文件的 SHA-256 |
| POST /api/materials/redact | material_id 加 regions，bbox_norm 为左上宽高比例。返回新 material_id、sha256 与预览链接 |
| POST /api/materials/ocr-local | 仅收核对过的派生图，传 material_id、sha256、reviewed=true、viewport_height、scroll_origin。可传 rotation、crop、frame_id 和 offset_ms。按同一输入 revision 校对，corrections 为从 0 开始的框号到文本，links 为框号对 |
| DELETE /api/materials/images/{id} | 使图、识别与关联逐屏记录退役 |
| POST /api/journey/feature-export | 先传 preflight_only=true，合格后以相同输入取 inputs_csv、features_csv 和 manifest |

单图限制 2400 万像素，旋转或裁剪后宽不超过 4096、高不超过 32000，按 1280 像素高度和 160 像素重叠切片。引擎超时 30 秒。上限不含排队时间。四点框映射回原始朝向，字高取两侧边长中位数。线性 sRGB 边缘背景与文字亮度中位数给出局部对比度，复杂背景无法稳定分割则未知。S 为条件字高与利益字高之比乘对比度之比，严格小于 0.12 才提示人工复核。该阈值未经真人校准。视口缺失不推断首屏，帧偏移不等于阅读时长。无组件时保留手录。

输入错误返回 422，示例为 `{"detail":[{"code":"rate_requires_bps","path":"body.QuoteV2.rules.0","action":"请按协议修正该字段后重新提交"}]}`。对象缺失为 404，修订冲突为 409。业务资料不足通过状态和缺项返回。完整字段以本地 /docs 的版本化模型为准。MCP 保留 38 个原工具，独立报价和本地 OCR 可直接使用 HTTP。

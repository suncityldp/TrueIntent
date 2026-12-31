# 家电活动第 3 天预测与第 14 天结算

## 操作与版本

从工作台“方案决策台 → 家电活动盲测”或首页地址末尾的 `/#campaign` 进入。第 3 天选取 [快照](../frontend/public/campaign-v2.json) 并保存锁档，第 14 天选择原快照、该锁档和 [结算](../frontend/public/settlement-v2.json)。示例为五人合成回放，不可投放。真实活动使用事前独立保存的原锁，不从结果重做预测。任何文案、范围、凭证或成本变更都须另取快照，注明 `parent_sha256` 和新 `evidence_revision`。可同时载入原锁查看原版状态及未解决项。文件仅交给用户指定的工作台主机，业务原件与下载报告请放在本机受控目录。

没有版本号的输入走旧协议，旧版只计算经济优选，按一次支付、全额退款重放。新版快照、结算文件均指定 `campaign_version=2`。两版共用同日分配、完整名单、分组规则和历史成熟度校验。时间采用商家时区，分配日算第 1 天。若只有汇总数，应走业务回填，不为活动补造名单。

- REST 使用 `POST /api/review/freeze` 上传快照对象，再以 `{campaign,saved,settlement}` 调用 `POST /api/review/settle`。锁档必须完整，重算内容不一致返回 422。所有计算在内存中进行，失败不会留下部分入账。
- MCP 的 `trueintent_campaign_freeze` 接受 `campaign_path`，`trueintent_campaign_settle` 还需 `saved` 和 `settlement_path`。两个路径均由本机服务读取。
- 在已安装依赖、配置好 PYTHONPATH=backend 的环境，命令行仅新建锁档，拒绝覆盖已有文件。可指定新的受控文件路径。

```powershell
python -m trueintent.campaign frontend/public/campaign-v2.json lock-v2.json
python -m trueintent.campaign frontend/public/campaign-v2.json lock-v2.json --settlement frontend/public/settlement-v2.json
```

## 读懂锁档

1. `pick` 按旧经济规则挑选，完全相等时保留对照。 `baseline` 以第 3 天未全退的已支付人数除以全分配人数。经济贡献按成熟历史中各状态的留存、全退比例估计。计算为留存销售额减留存货品成本、额外商补、支付者安装成本、退款者逆向成本，再折算每千名分配用户的元数。历史无部分退、价保预测参数，已知金额单列。成本缺失则不能给出唯一经济优选，`economic_pick` 为空。历史兼容的账本价格使用元，`unit_fen` 各项使用分。
2. `offers` 每版以 `scope`、`source_ref`、`observed_at` 和独立 `evidence` 复用文案扫描。未核价、凭证冲突、范围过期、未知资格、采集或复核不完整、视觉待审对应 `review_required`。明确低报、收费承诺冲突、完整复核确认未披露对应 `blocked`。只有补证、重审后符合要求的版本可标 `eligible_for_test`。示例采用合成独立凭证模拟分支，报告标明模拟，`publish_enabled` 恒为 false。
3. `release_pick` 仅在可测集合中选择。只有一版时列出名字并提醒尚未证明优胜。无候选、平局、缺少成本、人工区间覆盖翻转点均暂缓。在 `subsidy_range_fen` 中填含当前额的两个分值，服务会测试两端及当前商补上下各一分，给出单笔平局临界值。可用 `qualification_scenarios` 按名称传入其他资格的完整 offers，素材须一致。资格情景单列，主表不混合加权，情景可测选择不一致则暂缓。
4. 估计与结算均保留未购买者在分母。D3 首选变化只说明成本和历史转移率的影响，不能归因于文案改善。修订前后需另行测试。

## 事件与回填

`accounts` 为每个已分配匿名用户的最终履约状态，取 unpaid、retained、returned、cancelled、pending。每笔事件含实验、用户、订单、行、事件编号、来源、发生和入账时间、类型、方向及非负分金额。按时间重排，同一 ID 同内容在全量文件内只记一次，不同内容拒绝。每个用户最多一笔 payment；跨行以 `allocations_fen` 明示行额。商家实收的 payment 为顾客已付净现金，已体现在此款的优惠不得再作为成本上报。

| 事件 | 口径 |
|---|---|
| payment | buyer 付给 merchant。多次分期支付不纳入本协议 |
| partial_refund、full_refund、price_protection | merchant 退给 buyer。部分退低于余额，全退只退余额，三项合计不能超过原行实付。价保单列 |
| compensation | 额外补偿，不能与退款合并超退 |
| subsidy_received、subsidy_reversal | 平台或其他承担方实际补足商家，回退须以 reverses_event_id 指向原入账，按行和承担方校验 |
| merchant_subsidy、goods_cost、installation、reverse_logistics | 支付订单须逐项填报额外商补、货品、安装、逆向成本，确认无成本时填 0。缺项只报已知净额，完整贡献为空 |
| other_cost | 其他未计成本 |

第 3 天已知的部分退和价保填入对应 `states` 的 `partial_refund_fen`、`price_protection_fen`，部分退后仍持有者为 open。按 recorded_at 核对历史可见事实，窗口外调整单列。实际贡献为顾客支付减退款和价保，加实际补足，减补贴回退、补偿与各项未计成本。安装和逆向物流不因退款而清零。

逐屏回填和业务 CSV 可分别填写 `any_refund_users`、`fully_refunded_or_cancelled_users`、`retained_users`。仅知退款人数时无留存率，旧混合字段只在兼容通道保留探索性净支付结果。人民币分制金额字段包括 payment_fen、refund_fen、price_protection_fen、subsidy_received_fen、subsidy_reversal_fen、compensation_fen、total_cost_fen。最后一项为未含前述资金流的其余成本总计。不得同时填旧元金额。金额完整时，按每百分配用户与每百访客分别报告贡献。不得将不同分母或倍率的金额差解释为增量。

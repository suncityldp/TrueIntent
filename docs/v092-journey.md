# 逐屏盲测与事前特征

## 工作台步骤

1. 进入“录屏逐屏盲测”。正式模式从空白步骤开始。点“打开离线示例”才会载入三屏空调、六人固定回答与 299900 分的合成参照价。示例的 2 秒、11 秒、23 秒是帧时间。
2. 导入脱敏图片、录屏或手填文字，确认目标 SKU、规格和画面。每屏的“后台核价情景”接受按角色编号或星号索引的 v2 核价请求。简单账本仍可录入条件和金额试算。只有独立凭证匹配时才产生正式可比误差。合成参考会显式标示。
3. 选择自然浏览或读屏辅助。自然看图不附抄录和 OCR 文字，读屏辅助按屏单列。确认待发的目标、系统指令、角色、当前屏文字与图像。后续步骤只带该角色此前走过的回答摘要。返回或放弃后没有下一屏。确认只对本次请求有效。
4. 在修改单查看条件应披露和实际首见屏、当前可比人数、未知及误差方向。若为晚见或未见，先按证据补采或修稿。点“复制为 B”并保留对照条件，复查变化、待核事项与噪声判定。
5. 在“关联待投方案与业务回流”填写活动、实验、版本、SKU、人群及未来统计窗口，必要时明确冻结情景权重。浏览器使用设备本地时区录入后转换为带偏移的时点。下载绑定后，在“导出业务特征”输入补充资料和商家 IANA 时区。支持多份本地绑定文件和旧 v2 原始绑定文件。
6. 保存同一包的预测输入、特征 CSV 和映射清单。训练时按预测输入的原顺序加入结果计数，经业务数据页导入，训练页“高级训练选项”上传对应特征 CSV。预测时另用未来批次的预测输入与该批特征原文件，选择清单中的 logistic_plus_journey_v3 等模型。到期后在结果回流页导入真实结果。逐屏绑定核对沿用旧业务 ID 和快照，业务模型用清单中的新预测行 ID。两者不能混用。

## 协议

旧请求默认报告 v1，v2 固定六列保持原算法。新客户端向 /api/journey/preflight、evaluate、compare 或 jobs 传 report_schema_version=3。单链路允许 1 至 12 屏。以下字段属于步骤对象。

| 字段 | 含义 |
|---|---|
| reading_mode | natural 或 assisted。独立审计不进入模型。自然看图需有原图，不把 OCR 转录降级为盲测原文 |
| quote_inputs | 键为角色 ID，或以 * 代表共同情景，值为与 /api/promotions/quote 相同的 v2 请求。每屏支持单行同 SKU、数量和币种的独立核价。换资格或范围后不做同范围分解 |
| condition_scope | 按账本中的条件原句指定 required_by_step 和 applies_to。后者以角色 ID 为键，取 true、false 或 null。未给适用表表示全体，给出部分表后未列角色待核 |
| synthetic_reference_fen | 仅供固定回答测试，并强制带合成标识。不能与 quote_inputs 同用 |

角色 attributes 兼容会员、已领店铺券、是否有旧机三个旧中文键及 member、has_coupon、has_old_device。旧画像的属性值为字符串，填“是”“否”或“未知”。提供给模型的对应字段为布尔或 null。后台资格留在报价情景。

原生任务可用 Idempotency-Key 在运行进程内一小时去重。同键不同内容返回 409，取消后状态为 cancelled，不能冻结。预检和提交之间画面有变化时需重新确认。撤销或重新遮挡原素材后，受影响的逐屏报告和绑定仅保留匿名摘要及退役状态。旧任务、导出和重放不能恢复画面。此前由用户下载的文件、离线备份不在本机数据库清理范围内。

POST /api/journey/replay/{key} 传空对象只用快照事件重算。重核价时按 step_id 传包含 quote_inputs 的对象，生成子报告。POST /api/journey/feature-export 请求示意如下，替换真实绑定标识后使用。

```json
{
  "feature_family":"journey_v3",
  "timezone":"Asia/Shanghai",
  "preflight_only":true,
  "targets":[{
    "binding_id":"从绑定文件读取的64位摘要",
    "evidence_at":"2026-12-01T08:00:00+08:00",
    "source_ref":"catalog-01",
    "product_title":"空调",
    "product_description":"1.5 匹整套",
    "final_price_fen":299900,
    "channel":"jd",
    "traffic_source":"search",
    "attribution_window":"7d"
  }]
}
```

先读 ready 和 issues，补齐后再传 preflight_only=false，按 UTF-8 原样写入 inputs_csv 与 features_csv。返回 manifest 含每行的新旧 ID、绑定、快照、运行、时间窗、转换版本和摘要。旧文件若尚未在当前数据库登记，可加 legacy_bindings 原始数组，先验证摘要，仅作探索。日期通道要求冻结早于统计开始的商家当地日期。统计结束为开区间，计算最后覆盖日时减一微秒。事后凭证不得倒签。系统能校验来源引用和时间字段，无法证明商家填写内容的真实性。

## journey_v3 特征字典

固定版本 journey-3.0。金额均值以分为尺度，模型列保留小数分。每个字段均带 __missing 数值标记与 __reason 元数据。缺失数值的 CSV 单元格为空。原因文本不进入模型。

| 字段 | 计算口径 |
|---|---|
| first_signed_gap_fen、first_mae_fen | 首屏同口径可比者的加权平均参照价减理解价、绝对误差均值 |
| first_under_share、first_over_share、first_mean_under_fen | 同一分母内低估和高估的权重比例、低估金额正部均值。仅低估者均值在逐屏 distribution 单列 |
| verified_share、unverified_share、price_unknown_rate、first_comparable_share | 首屏进入权重中有参照、无参照、明确未知或不可解析价格、可比的各自占比。接口失败单列 |
| max_adjacent_delta_fen、paired_coverage、pair_ess、has_rankable_pair | 同人同范围相邻差达到 ESS 和覆盖门槛后，按均值、覆盖、较早步骤取一对。第一项取正部，其余保留该组实际值。没有合格配对时前三项缺失 |
| first_condition_step、last_condition_step、complete_disclosure_step | 各项首次见到的最早和最晚屏，以及全部适用条件完整披露屏。无要求条件不填步号 |
| required_condition_count、unseen_condition_count、late_condition_count | 要求数、未见数、晚见数。采集全失败时三项缺失 |

v2 旧冻结如有对应事件，可重算实际配对。同摘要事件不足时保留历史缺失，旧估算不自动升级为独立核实。模型预处理按各训练折中位数拟合，整列不可用时使用固定 0 并保留指示列。预测复用模型文件中的参数。训练包记录列顺序、单位、依赖版本、不可用列及分组。按实验留出时应保持同活动衍生版本的实验标识一致。按时间留出时排除重叠窗口。训练与验证中的合成支付标签只用于复现工程通路。

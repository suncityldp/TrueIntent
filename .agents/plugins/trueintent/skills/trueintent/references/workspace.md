# TrueIntent 0.9.1 · MCP 工具与样例

38 个工具共用当前 Python 环境。相对路径从 MCP 进程的工作目录解析，下例从仓库根目录运行。跨端复盘需让 Web 与 MCP 使用同一个 `TRUEINTENT_DB`。MCP 直接调用后端，无需启动 Web 服务。使用 `tools/list` 查看完整输入结构。

## 延迟反馈与家电活动

- `trueintent_review_analyze` 使用 `{"demo_hours":72}` 试跑，可选 24、72、168。业务数据改为同时传 `history_path` 和 `snapshot_path` 的 UTF-8 CSV。每个文件上限 16 MiB。历史点击需已满 14 天，快照只计观察时点前已知的支付与退款。
- `trueintent_review_allocate` 的 `curves` 是各组按 1 至 3 个名额排列的累计覆盖概率。例如 `{"curves":{"空调":[0.39,0.89,0.96],"冰箱":[0.5,0.92]},"slots":4,"target":0.9}`。覆盖概率表示名单包含最终第一名的可能性。
- `trueintent_campaign_freeze` 例 `{"campaign_path":"frontend/public/campaign-demo.json"}`。保留完整输出对象和 SHA-256，禁止依据结算重新生成原预测。
- `trueintent_campaign_settle` 使用相同的 `campaign_path`、原对象 `saved` 和 `settlement_path`，样例结算文件为 `frontend/public/settlement-demo.json`。`gain` 是基线错选损失减预测错选损失。

两张 CSV 的首行依次如下。

~~~csv
start,group,arm,clicked,paid,refunded
start,as_of,group,arm,clicks,paid_clicks,refunded_clicks
~~~

## 内容运营

- `trueintent_creator_preflight` 输入两版标题 `a`、`b` 和 `script`，可填 `cover_a`、`cover_b` 及 `history_path`。`frontend/public/preflight.csv` 只提供表头。使用历史排序时，按表头填写同一平台、账号与形式下已满 7 天的作品。没有历史时省略此参数。`unmatched` 是脚本缺失的数字，`late` 是未在前 120 字出现的数字。
- `trueintent_creator_vision` 需要 `provider` 中的 `base_url`、`chat_model`、`enable_vision=true`。传 `script` 和两项 `options`，每项填 `title`、`caption`、`image`。图片为本地 JPEG 路径，长边至多 1280 像素。普通盲评 3 次调用，附帧至多 3 张。`joint=true` 用 5 次调用，`frames` 从第 0 秒起每 5 秒一段按顺序传 `seconds` 与 `image`，最多 6 帧。
- `trueintent_creator_compare` 输入示例如下。两版可都省略未采集的 `held_5s`、`midpoint`、`completed`、`follows`。`metric` 可选任一已采集指标或 `clicks`。各率以曝光人数为分母。

~~~json
{"metric":"completed","a":{"impressions":30000,"clicks":2400,"completed":1520},"b":{"impressions":30000,"clicks":3150,"completed":1160}}
~~~

- `trueintent_creator_forecast` 例 `{"file_path":"frontend/public/creator-demo.csv","days":7,"target":10000}`。`days` 可选 7 或 30，目标值为正整数。
- `trueintent_creator_lock` 写入已确认的预测。`factor` 选 `title`、`cover` 或 `opening`。`pick` 选 A、B 或 null。可传不同方法的 `comparator` 与主判断一同锁定。

~~~json
{"platform":"B站","account":"示例","format":"视频","audience":"老粉","trial_id":"demo-01","factor":"title","metric":"completed","method":"编辑","a":"显存实测","b":"量化实测","pick":"A","randomized_single_change":true}
~~~

- `trueintent_creator_template` 只传 `lock_id`，将返回的 `csv` 保存为 UTF-8。保留列顺序与编号，发布时间须晚于锁定时间，使用 Unix 秒。
- `trueintent_creator_import` 传 `file_path`，单批导入满 7 天的结果。查看 `added` 和 `unchanged`，任一行冲突会整批回滚。
- `trueintent_creator_dashboard` 传 `{}`，从 `items` 取实验编号与结果，`groups` 查看分组统计。
- `trueintent_creator_failures` 传 `{}`，取 `cases` 数组供离线复算。改稿用面板中的锁定编号。
- `trueintent_creator_revise` 传 `lock_id`、`provider` 和 `script`。仅允许已结算的失误，调用模型 3 次进行改稿、正序和反序复测。

## 电商与校准

| 场景 | 工具 |
| --- | --- |
| 人群生成、检查、行为日志拟合 | `trueintent_generate_personas`、`trueintent_validate_personas`、`trueintent_ground_personas_from_logs` |
| 文案、竞品、犹豫追问 | `trueintent_compare_offers`、`trueintent_compare_shelf`、`trueintent_followup_hesitant` |
| 促销规则、理解偏差、详情页 | `trueintent_scan_promo_compliance`、`trueintent_audit_stimulus_comprehension`、`trueintent_evaluate_pdp_sequence` |
| 概念与定价 | `trueintent_test_concept_pricing` |
| 长图切分、单链路与双链路 | `trueintent_slice_long_screenshot`、`trueintent_evaluate_app_journey`、`trueintent_compare_app_journeys` |
| 宿主盲评 | `trueintent_prepare_host_judging`、`trueintent_aggregate_host_judging` |
| 锚点、温度、误差与缓存 | `trueintent_list_anchor_packs`、`trueintent_optimize_ssr_temperature`、`trueintent_uncertainty_calibration`、`trueintent_cache_status` |
| 业务样本导入、记录与训练 | `trueintent_import_business_data`、`trueintent_list_business_imports`、`trueintent_train_business_model` |
| 冻结预测与对账 | `trueintent_freeze_business_forecast`、`trueintent_reconcile_business_forecast` |

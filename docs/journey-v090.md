# TrueIntent 0.9.0 逐屏盲测

顾客没旧机，主图却写着「到手 2,499 元」。到结算页才看见补贴资格，实际应付 2,999 元。运营需要知道低估从哪里开始、哪一屏才纠正，以及把资格写在首屏有没有减少误读。

## 离线试用

在仓库根目录构建并打开本地工作台。首次构建需要安装依赖，运行内置示例无需联网或模型密钥。

```powershell
docker build -t trueintent:v090-local .
docker run --rm -p 127.0.0.1:18910:8000 trueintent:v090-local
```

浏览器访问 http://127.0.0.1:18910/ 。临时容器删除后其中的记录消失。如需长期保留，启动时将独立数据卷挂到 /app/data。Windows 本地已有开发环境时也可以在根目录执行以下命令。

```powershell
npm.cmd --prefix frontend run build
$env:PYTHONPATH="backend"
$env:TRUEINTENT_DB="$PWD\data\journey-090.sqlite3"
.\.venv\Scripts\python.exe -m uvicorn trueintent.api:app --host 127.0.0.1 --port 18910
```

1. 工作台首屏点「录屏逐屏盲测」→「打开离线示例」→「检查并开始盲测」。三屏分别位于 00:02、00:11、00:23。点「定位第 3 屏」核对原承诺和资格，切换全体、配对、角色或分组看分母。
2. 点「复制为 B」，复核首屏改稿后点「检查并复测 A/B」。仅替换首屏披露。固定回答来自 [golden.json](../examples/journey-v090/golden.json)，只能用于内置面板与示例文字。自定义素材请切换回工作台面板。仅有文字时不评价字号和视觉位置。
3. 下载 JSON 与 Markdown，刷新或从历史打开同一运行。需修订时选「校正证据并重测」。若只改账本，填好核价情景后选「仅重算账本」，保留原事件，另存子版本。
4. 用自己的录屏时，先在电脑上传，或由同一局域网的手机扫码上传多图、长图或录屏。局域网接收可使用项目原有的 `scripts\start-trueintent.ps1 -Lan`。内置示例走静帧路径。真实录像离线复现使用本机 FFmpeg，执行 `$env:PYTHONPATH="backend"` 后运行 `.\.venv\Scripts\python.exe scripts\journey_v090_demo.py`，输出在 reports/journey-v090。

## 采集与隐私

- 先标关注区再复核。局部差分优先保留小字变化。倒计时、键盘或播放控件可标为「动画」并应用去抖，价格、资格、费用与规格框优先。模糊转场与相似帧都能找回。没有 OCR 时，变化提示不能自动确定具体字义。短于采样间隔的变化可能漏掉，可补图。每段最多 120 个候选，推理时人工选 2–12 屏。单张可转快扫。长图切片是阅读顺序。
- `source_id/frame_id/step_id` 分别标识素材、候选、事件。改顺序只更新 step_index。timestamp_ms 为源时间，旧 elapsed_seconds 保留源偏移秒数，不当作停留时间。长图保留 y_start、y_end 与 overlap_px。无来源时间留空。证据按 evidence_id 关联，bbox_norm 是经校正图上的左、上、宽、高，取值 0–1，不越界。无框核对整屏。
- 先遮挡再识图。遮挡写入新图并清除本屏旧文字和框选，需再次确认。核对将要发送的图、描述、操作、角色、账本与识别文字，避免填入真实个人信息或凭证。自动检查只覆盖常见格式。原素材仍按本地素材库策略保存。历史原图已清理时显示不可用，仍可读数值和文字。导出含脱敏文本、证据引用和模型回答，不内嵌视频、图片或服务凭证。
- 有效输入按实际附件与当屏文字判定。vision 表示确已附图，text_only 仅文字，price_only 只能读价，none 阻止执行。缺图可用有效文字降级。data_quality.steps 记录 image_hash、附件数、来源、范围、问题及修复建议。低置信 OCR 请先人工核实。后台规则、任务名、总步数、其他角色、未来图文与文件路径隔离在调度端。评审只收到当前屏及自身已见内容。

## 如何读数

| 字段 | 口径 |
|---|---|
| status / execution_status | 探索性结果与实际执行状态分开。新客户端传 report_schema_version=2。metric_version 为 journey-2.0，prompt_version 为 journey-blind-v2。 |
| counts | entered、answered、continued、panel_exit、failed、price 按初始面板，abandoned、hesitation、backtrack 和 price_unknown 按本屏有效回答。每项带人数、权重与分母。 |
| outcomes | continue、hesitate_continue 进入下屏，在末屏才完成。abandon 为显式退出，backtrack 转待核实。无效、技术失败、取消单列，终止后不再取下一屏。每题至多两次尝试，重试绕过缓存，只计一份最终事件。 |
| terminal_completion_share / overall_abandon_share / unknown_share | 初始权重 W，完成 C，明确退出 A，未确定 U。三项依次为 C/W、A/W、U/W。known_completion_rate 为 C/(C+A)，无已知结局为空。completion_bounds 为 [C/W,(C+U)/W]。 |
| mean_perceived_price / terminal_mean_perceived_price | 本屏有效总价的加权均值及真实末屏报价均值。明确退出当屏的有效报价可用。各屏人群可能不同，截面差 cross_sectional_delta 仅供描述。 |
| vs_previous / vs_first | 分别与相邻前屏和首屏独立求交。按角色 ID 配对，报价类型、币种、单位、数量、SKU、规格、可选服务须一致。缺前价、缺当前价、此前退出、未确认 SKU、对象改变见 excluded。 |
| delta / relative_delta / positive_burden | 同一组人的加权平均价差、价差除以配对基期均价、正差截零后的加权平均。金额以该币种元计，展示两位。基期为 0 时相对值为空。up/flat/down_share 的分母为配对权重。 |
| pair_count / panel_coverage / weighted_coverage / pair_ess | 配对人数、占全体人数比例、占初始权重比例、配对权重和的平方除以各权重平方和。无配对时金额与 ESS 为空。一对仅个例，默认 ESS 至少 3 且权重覆盖至少 50% 才可排名。此门槛用于展示。 |
| max_adjacent_shock_step / max_price_shock_step | 通过门槛的正向单步最大值和累计最大值。price_shock_vs_step1 在 v2 对应 vs_first.delta。无正向上调、样本不足和无法估计分别提示。 |
| quotes / mean_signed_gap | P 为感知总价，T 为适用核算价，G=T−P，正数为低估。仅同一角色两端四个金额都已知时分解 ΔP=ΔT−ΔG。无账本仍能算同人差。 |
| comparison.metrics | 模拟完成和主动退出均按 B−A 的百分点。完成只取双方已确定的同一人。旧 terminal_completion_diff_a_minus_b 保留 A−B 的比例单位。绝对误差改善取配对平均值 abs(G_A)−abs(G_B)。缺报价、意向或明确理解回答各自排除。 |

比较按稳定事件 ID 对齐。目标屏、因素、角色权重、模型、先验、种子配置、账本与商品须核对。seed 记录配置，模型快照标明是否发送。非目标变化在 confounds 中列明。只修改文字时，双边使用确认后的纯文字。视觉复测上传 B 修订图。结局不全时，全面板边界为 100×[B 下界−A 上界，B 上界−A 下界]。噪声带只描述本次面板。未达判断门槛时 v2 的 leader_id 为空。

## 接口与复算

启动服务后可在 /docs 查完整类型。以下请求从服务本地读取示例素材，不需要外部提供方。

```powershell
$api="http://127.0.0.1:18910/api/journey"
$draft=Invoke-RestMethod "$api/demo?variant=A"
$body=[Text.Encoding]::UTF8.GetBytes(($draft | ConvertTo-Json -Depth 80))
$r=Invoke-RestMethod "$api/demo/run" -Method Post -ContentType application/json -Body $body
Invoke-RestMethod "$api/$($r.id)"
Invoke-WebRequest "$api/export/$($r.id)?format=md" -OutFile journey.md
Invoke-WebRequest "$api/export/$($r.id)?format=json" -OutFile journey.json
```

- POST /api/journey/preflight 接收单链路或对比请求。将 examples/journey-v090/invalid.json 送入预检可看 ready=false。实际评审使用 POST /api/journey/evaluate 或 /compare，模型信息放 provider。异步 POST /jobs 后按返回 ID 查询 GET /jobs/{id}，POST /jobs/{id}/cancel 取消。任务进度为进程内状态，持久化报告通过 /history 与 /{id} 重开。
- 每屏的 scenario 示例为 `{"sku_id":"AC-15","unit_price":2999,"rules":[{"id":"old","kind":"trade_in","amount":500,"eligibility":"unknown","source_text":"交旧机减500元"}],"fees":[{"id":"height","name":"高空费","amount":200}],"bindings":{"p00":"yes"},"groups":{"yes":{"old":"eligible"}}}`。后台规则使用既有优惠试算。未确定资格列可能报价，多个关联条件可提供 alternatives。不要把分期、起价、定金作为总价。
- POST /api/journey/replay/{单链路运行ID} 的请求体可为 `{}` 或 `{"ac-1":{"sku_id":"AC-15","unit_price":2999}}`。键为原 step_id，替换整个该屏情景。快照校验后按标准化事件复算，无需密钥。比较结果可分别取 journey_a 与 journey_b 的运行 ID。
- POST /api/journey/bind/{单链路运行ID} 使用 campaign_id、experiment_id、variant_id、sku_id、audience_id，可加 segment_id，measurement_start 和 measurement_end 传含时区的未来起止时间。多个情景须显式 use_frozen_weights。返回业务行 id、snapshot_id、binding_id、特征、缺失、版本、来源摘要与冻结时点。POST /api/journey/reconcile 使用带这三个 ID、variant_id 和 observed_at 的结果数组。统计结束后才能回流。示例脚本以模拟时钟生成，复现时按新绑定重建 ID。
- [特征](../examples/journey-v090/features.json)与[结果](../examples/journey-v090/outcomes.csv)分开。只接收 journey_v2 白名单，缺失留 null。优先按分配用户计，无分配仅按访客描述。净成交扣退款人数，退单量另记。每百人净贡献按 100×(支付额−退款额−已含退单损失的总成本)/分母，不再重复扣优惠。缺成本时只读净成交。未训练新预测模型。

## 宿主代评

MCP 使用原工具。先调用 trueintent_evaluate_app_journey，传 `preflight_only:true`、`host_mode:true` 及下面 payload 中的字段。再把整个对象交给 trueintent_prepare_host_judging。

```json
{"scenario":"journey_funnel","payload":{"report_schema_version":2,"personas":[{"id":"p01","segment":"示例","need":"空调","weight":1,"budget":3300}],"steps":[{"step_id":"one","step_index":1,"sku_id":"AC","visible_summary":"本款标价 2999 元"},{"step_id":"two","step_index":2,"sku_id":"AC","visible_summary":"实付 2999 元"}]}}
```

逐人逐轮取 copy_tasks 中的一条，独立新会话只送当前 system、prompt 与对应脱敏图。tasks 中的本地路径仅供本机宿主读取。已读完整素材或账本的宿主上下文未隔离。用实际 packet_id 和本轮 task_id 组装 judgments，调用 trueintent_aggregate_host_judging。单条回答可用 `{"step_action":"continue","perceived_price_now":2999}`。next_step_required 时换新任务，completed 后按运行 ID 查看结果。重复或错轮回传不会新增有效事件。

## 升级与回滚

停写后备份原 SQLite 数据库与素材目录，保留旧程序和前端。新库沿用 journey_evals 并幂等新增 journey_bindings。旧记录走 legacy_v1 只读适配，保留旧数值，缺少明细时不推造配对。旧请求省略版本仍可用，读取者须留意升级警告，历史结果不与 v2 横比。回滚时停掉新版，切回备份的程序与数据库副本，保留新版库供追溯。不要把开发中的未提交工作重置到 HEAD。

## 后续试点模板

按顺序使用 examples/journey-v090 下的四份 pilot CSV。先用经许可的 30–50 条脱敏家电链路做双人独立标注和分歧复核，按活动与 SKU 留出。真人逐屏问答允许未知，主动问价会改变注意力。用相同预算比较人工、规则、多图、逐屏、逐屏加核价，分开统计事实错误与真人误解。最后在 2–3 家商户预注册分流、最小可检测差异、退款窗口、停止规则与主指标，保留负向结果和区间。以上仅交付空模板。

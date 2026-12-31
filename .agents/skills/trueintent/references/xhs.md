# 小红书图文操作

以下 JSON 可直接传给 `trueintent_creator_preflight`。查看 `tools/list` 获取结构。无 MCP 时，在项目根目录用 `python scripts/start_mcp.py --xhs 输入.json`，或用 `--xhs -` 从标准输入读取一份 UTF-8 JSON。查本地文件时仅用本次授权的路径。项目根目录是相对路径的起点。模型服务密钥不得写进样例、聊天或回执。

## 单篇与改稿

先核对读者、期望动作、入口及已有材料。用 `{"platform":"xiaohongshu","action":"catalog"}` 获取目标和入口。没有确认主目标时传 general，不把 search 当作目标。缺少内页原文时用空字符串保留图号。

```json
{"platform":"xiaohongshu","title":"双人陶艺体验共168元","cover_text":"周末陶艺","body":"每人168元，两个人一起是336元。含泥料与烧制。","brief":{"version":2,"objective":"consult","entry":"search","query":"双人陶艺多少钱"},"pages":["成品另约时间到店取件。"]}
```

- `action=inspect_image` 加 `file_path` 和 `redacted=true`，逐张检查本地 JPEG、PNG 或 WebP。先确认已经脱敏，核对 OCR 再填封面和内页。单篇也支持 `cover_path`。
- `action=compare_edits` 的 a、b 各传一份上述笔记，去掉内层 platform。看 lost、gone、added、kept 和两版 decision。删除约束导致风险消失时不能认定改进。

## 试读

```json
{"platform":"xiaohongshu","action":"panel_estimate","data":{"goal":"save","entry":"feed","personas":["想收藏操作步骤的初学者","熟悉工具但找不到按钮的读者"],"a":{"title":"排查重复操作","cover_text":"先找设置","body":"先核对设置，再做一次对照。","pages":[{"text":"检查历史保留开关。"}]},"b":{"title":"为什么重复排查？","cover_text":"开关在哪里","body":"先核对设置，再做一次对照。","pages":[{"text":"检查历史保留开关。"}]},"cross":true}}
```

- 无 provider 只算请求上限。真要试读时先在 data 加入用户指定的 provider，含 base_url、chat_model、可选 call_budget 和 enable_vision，重新估算。1 至 4 类读者分别记录，一版或两版均可。搜索入口加 query。自然看图用 mode=natural 并提供所有图片，辅助阅读用 assisted。需要交叉对比时两版只更改标题和封面。
- 图片放在外层 images 数组，每项如 `{"draft":"A","page":1,"file_path":"cover.jpg","redacted":true}`。页码从封面 1 开始，内页必须在 data.a.pages 或 data.b.pages 预留对应对象。可用图片数据代替文件，勿重复提交。图片经本地压缩再试读。
- 向用户说明服务地址、模型、素材、最大请求量与图片数，费用未知时明确说明。仅在明确授权且 budget_ok 后才改为 panel_run，保留所有原参数并在 data 添加 consent=true 与本次 fingerprint。材料、模型或读者变化后须重新估算。检查各路径的引文、停止点、复述、换序反转及弃权，不把组合建议归因给单项。
- 两轮快读用 action=reader，data 含已授权的 consent、provider、note，note 为不含 platform 且无内页的笔记。快读调用两次，无需为快读额外执行 panel_run。

## 图文复盘

以下占位请求默认不写入。按真实场景填写，核对后才将 confirmed 设为 true。

```json
{"platform":"xiaohongshu","action":"outcome_lock","data":{"account":"示例门店","audience":"周末找活动的情侣","mode":"observation","goal":"consult","entry":"search","traffic":"organic","unit":"people","denominator":"readers","definition":"同一位顾客问档期只记一次，排除纠错","window_days":7,"factor":"bundle","reason":"核查双人报价能否减少误读","confirmed":false,"a":{"title":"双人陶艺多少钱？","body":"每人168元，双人336元。"}}}
```

- 锁定后用返回的 id。action=outcome_template、outcome_history 均在外层传 id。导入用 outcome_import，外层传 id、file_path 和 confirmed。手填用 outcome_record，外层传 confirmed，data 填 id、post_id、source、published_at、window_end、a（base、actions、可选 guard）、complete，时间用 Unix 秒。补录只能填空缺，保留初次凭证。双版的独立窗口按工具结构填写。
- outcome_dashboard 无需 data，按账号、目标、入口和统计口径核对 groups、items。复测用 outcome_lock，在 data.parent_id 填已完成记录编号，同账号同目标，新建版本。素材摘要 asset_hashes 首项为封面，之后按页排序。
- 日常观察不选赢家。随机比较需事前锁定两版单一变化、主要结果、业务阈值、样本量和保护指标，mode=random、randomized=true、unit=people、denominator=assigned，回填核实两组不交叉后再填 disjoint。保留未决、冲突和弃权。

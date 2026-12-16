# TrueIntent v0.9.0 本地验收报告

2026-12-16 · 开发基线为 main 的 `24d734ca5a9876343e283742b60fae3ce0703f38` 及当时已有的工作树改动。复现本报告请使用包含本文件的提交。仓库已有的 `v0.9.0` 标签指向另一条开发分支的 `f621baf`。

**T00–T08 已实施。完整离线回归 452 通过，0 失败、0 错误、0 跳过。** 其中新增旅程测试文件收集 32 项。下表按验收 ID 组织，多项共享一项测试，另有参数化边界测试。结果来自 [JUnit 提取记录](journey-v090/regression.json)。前端生产构建、Chromium 交互、扩展实际加载、真实 FFmpeg 抽帧以及新克隆的 Docker 构建和容器检查通过。固定回答仅检验工程逻辑。

[操作与接口](../docs/journey-v090.md) · [浏览器导出 JSON](journey-v090/comparison.json) · [修改单](journey-v090/comparison.md) · [录屏结果](journey-v090/recording.json) · [录屏修改单](journey-v090/recording.md) · [错误请求](journey-v090/error.json) · [业务复算](journey-v090/reconciled.json)

## T00 基线与回归

- 基线读取本地分支、未提交文件、pytest.ini、CI、依赖、前端脚本、存储与既有测试。工作树含已有的可靠性、运营、内容与旅程改动，和 HEAD 有差异。没有回退这些文件来重造旧缺陷。旧入口 evaluate、compare、history 和按 ID 读取保留，沿用 SQLite journey_evals。现有 24 个 MCP 工具继续可用。
- 运行 `git status --short`、`git rev-parse HEAD`、`python -m pytest --collect-only -q backend/tests/test_journey_funnel.py` 收集原有 6 项。下列五文件基线共 21 项通过，2.75 秒。前端基线可构建。新增测试最初发现缺末屏聚合字段、缺已知完成率、空刺激未拦截、前缀受未来信息影响。
- **P0-01** 起点已得到同人差 0、1 对、第 2 屏均价 2,999。新版分别输出截面 +500、同人差 0、1/2、末屏均价 2,999。仅个例，无群体上调排名。
- **P0-04** 起点已得到完成 80%、主动退出 0%、未确定 20%、边界 80%–100%。新版补齐已知完成率 100%、技术失败 2 人、双方 8 对、完成 B−A 0 个百分点、全面板 0 至 +20 个百分点，暂无法区分。
- 旧测试保留数值断言，版本断言同步 0.9.0，原同款排名夹具补明确 SKU，新增未确认 SKU 不排名反例。开发中一次旧基准目录改名遇到 WinError 5，单测和独立临时目录全量重跑通过。一次 focus 路由置于 app 初始化前导致收集错误，移回注册区后复测通过。去抖改动曾影响旧 elapsed_seconds，已恢复源偏移秒数并复测。损坏长图的解码异常改为可操作的中文提示。
- 快速组 435 通过，17 未选，305.35 秒。慢速组独立执行 17 通过，421 未选，174.34 秒，当时尚未加入最后一批快速用例。随后不分组跑全量 452 通过，474.33 秒。最后一处损坏图片错误提示修改后，受影响的六个文件 53 通过，39.96 秒，并重新构建镜像、实测手机端错误恢复。以上为相互重叠的运行。唯一警告为 Starlette TestClient 使用 httpx 的弃用提醒。

## 开发顺序与验证入口

| 顺序 | 主文件或模块 | 实施内容 |
|---|---|---|
| T00 | 原五个测试文件、storage.py | 采集和对照基线 |
| T01 | journey_funnel.py、host_judging.py、provider.py | 白名单消息、当前画面摘要、输入门禁、宿主复制包 |
| T02 | journey_funnel.py、journey_metrics.py、host_judging.py | 逐屏推进、重试、取消、终止和互斥结局 |
| T03 | journey_metrics.py | 截面、同人、覆盖、有效人数和上调定位 |
| T04 | journey_quote.py、promo_compliance.py、既有 pricing.py | 资格情景、服务费、价格事实和条件披露 |
| T05 | mobile_ingest.py、FrameReview.tsx、MobileCapturePage.tsx | 候选、去抖、区域复核、像素遮挡和手机上传 |
| T06 | journey_report.py、api.py、storage.py、JourneyStudio.tsx、JourneyReport.tsx | 进度、证据、历史、快照、重放和双格式导出 |
| T07 | journey_compare.py、JourneyStudio.tsx | 单因素改稿、独立记忆、配对差额和混杂检查 |
| T08 | journey_demo.py、journey_business.py、business_features.py、JourneyBinding.tsx、mcp_server.py、chrome-sidebar | 多端示例、业务冻结、结果复算、打包与回归 |

## 32 项验收对照

以下 Python 测试名均来自 [test_journey_v090.py](../backend/tests/test_journey_v090.py)。浏览器项还执行了 [journey_v090_browser.cjs](../scripts/journey_v090_browser.cjs)。每行均通过。

| ID | 实际测试 | 主要观测或断言 |
|---|---|---|
| P0-01 | test_vectors[P0-01] | 截面 +500，同人 0，1/2，末屏 2,999，不排名 |
| P0-02 | test_vectors[P0-02] | 截面 +700，基期 2,999，同人 +200，仅个例 |
| P0-03 | test_vectors[P0-03] | 两屏各 50% 未知，0 对，差额、涨幅和 ESS 为空 |
| P0-04 | test_p0_04、test_p0_04_v09_15_16 | 8 对差 0，全面板 0 至 +20 个百分点，不判胜 |
| P0-05 | test_p0_05_v09_02_03、test_invalid_actions | 返回核实与无效响应独立，缺意向留空，无已知结局时比率为空 |
| P0-06 | test_p0_06、test_p0_06_v09_01_12_wire、test_ab_gate_and_scope | 空输入零调用，损坏图可降级，丢图与任一侧阻塞均检查，实际 API 返回 422 |
| P0-07 | test_p0_07_08_v09_08_09 | 北京与旧机逐项核对，补齐两项才通过 |
| P0-08 | test_p0_07_08_v09_08_09 | 2,500.00、到手价或其他券金额不算本项封顶，明确同项 500 才通过 |
| P1-09 | test_p1_09_10_v09_10、test_unconfirmed_not_ranked | 换规格 +800、费用 +200，跨 SKU 首末差不可用 |
| P1-10 | test_p1_09_10_v09_10 | 2,699 / 3,199，未知给条件报价，2 人可核验 |
| P1-11 | test_p1_11_v09_11_12 | 倒计时不加步骤，小字改价可恢复，末帧 other，关注区优先 |
| P1-12 | test_p1_12_v09_17_business、容器 REST | 合成每百人净贡献 720 / 865，B 高 145 |
| V09-01 | test_v09_01、test_p0_06_v09_01_12_wire、test_v09_01_02_03_13_host | 改未来与账本不改前缀，改当前可见文字变更当屏请求，宿主逐轮复制包一致 |
| V09-02 | test_p0_05_v09_02_03、test_v09_01_02_03_13_host | 退出、返回、失败终止，第三屏不再发给这些人 |
| V09-03 | 同上、test_no_orphan_completion_or_duplicate | 重试仅一次有效事件，重复回交幂等，错包拒收，取消保留已完成 |
| V09-04 | test_vectors[V09-04] | 加权 +12.50，正向负担 15，上涨 50%，ESS 16/6，不排名 |
| V09-05 | test_vectors[V09-05]、test_v09_05_07_19 | 从零增加 200 时涨幅为空，另一组相邻 +150、累计无正上调 |
| V09-06 | test_vectors[V09-06] | 均值差 0，正向负担 33.33，上涨 1/3 |
| V09-07 | test_v09_05_07_19、test_vectors[P0-01] | 中间缺报仍可算首末 +30，邻屏不可用，只有早退者报价时末屏为空 |
| V09-08 | test_p0_07_08_v09_08_09、test_no_imputed_price_or_intent | 分期、定金、起价、总价分开，缺失不补数字 |
| V09-09 | test_p0_07_08_v09_08_09 | 费用逐条判断，处理豁免、任选与复杂条件待核实 |
| V09-10 | test_p1_09_10_v09_10、test_v09_10_14_replay | 感知 +500，实际 0，低估 500→0，账本重放沿用事件 |
| V09-11 | test_p1_11_v09_11_12、test_v09_10_14_replay、浏览器 | 13 个候选均保留，单帧提示，长图重叠、恢复、来源、修订号持久化 |
| V09-12 | test_p1_11_v09_11_12、test_p0_06_v09_01_12_wire、浏览器 | 越界框 422，送模像素为黑，虚拟手机号从旧文字清除，导出不带密钥和图像数据 |
| V09-13 | test_v09_13_18_20_api_and_mcp、test_v09_01_02_03_13_host、浏览器 | 核对 REST、MCP、宿主、历史与示例的证据、提示和结局，侧栏证据 ID 与同一 Web 报告一致 |
| V09-14 | test_v09_10_14_replay | 临时 SQLite 两次初始化、旧载荷不变、原图不可用、同事件重放 |
| V09-15 | test_p0_04_v09_15_16 | A 退出仍可跑 B，首轮记忆独立，事件错位不配价，A/A 为零，意向缺失为空 |
| V09-16 | test_p0_04_v09_15_16 | 场景、非目标图片、原模型与角色权重变化列入混杂 |
| V09-17 | test_p1_12_v09_17_business、容器 REST | 白名单、时序、错版、错快照、重复行与缺成本均检查 |
| V09-18 | test_vectors[V09-18]、test_v09_13_18_20_api_and_mcp、浏览器 | 离线示例、定位、复制 B、复测、下载解析、刷新，未增加推理调用 |
| V09-19 | test_v09_05_07_19、test_p0_06、test_vectors[P0-02] | 无图、全退、全失败、个例分开，严格 JSON 可序列化，无虚假流失首位 |
| V09-20 | test_v09_13_18_20_api_and_mcp、浏览器 | 实测三种宽度，键盘定位并复制，下载后核对两种格式和时间戳 |

## 合成验算与端到端实测

同款 AC-15 单台，6 人等权，均无旧机，适用应付 2,999 元。以下数值取自浏览器下载文件和录屏脚本输出。两条路径分别创建素材和运行 ID，数值一致。

| 时刻 | A 感知均价 | A 同人相邻变化 | A 平均低估 | B 感知均价 |
|---|---:|---:|---:|---:|
| 00:02 | 2,499 | — | 500 | 2,999 |
| 00:11 | 2,665.67 | +166.67 | 333.33 | 2,999 |
| 00:23 | 2,999 | +333.33 | 0 | 2,999 |

每段 6/6 对，累计 +500 元。A 第 3 屏才交代地区、交旧和审核，末屏 1 人退出。B 只替换首屏披露，6 人均完成。首屏 MAE 从 500 降到 0 元，完成从 5/6 到 6/6，B−A 为 +16.67 个百分点。leader_id 为空。固定回答没有明确提供的理解结果保留未知。

- Windows 11、Python 3.14.3、FFmpeg 6.0、Node 26.3.0。运行 [脚本](../scripts/journey_v090_demo.py) 实际解码 25 秒、540×960 录屏，1 帧/秒共 25 帧，默认保留 3 帧，按来源选择 2、11、23 秒等价场景。抽帧 0.499 秒，抽帧及一次本机 HTTP 单链路检查总计 4.406 秒。6×3=18 个请求，每次只附当前帧，0 重试、0 命中、0 独立 OCR。相同固定夹具另跑两次，快照摘要与比较对象一致。[耗时](journey-v090/performance.json) · [本机替身收到的消息与图片摘要](journey-v090/wire.json)
- Chromium 160.0.8195.19，Playwright Core。禁止外部页面请求，扩展默认本机 8000 健康探测被拦截，改连隔离服务。实际上传、遮挡、阻塞、确认后向本机替身发 9 次请求，逐一比对当屏图片 SHA-256。用键盘进入示例证据并复制 B。复测、下载、刷新、手机采集与扩展示例后仍是 9 次。手机会话实传多图，损坏图片显示错误且原两张保留，重新上传长图成功，录屏返回 25 个未复核候选、3 个默认选中。侧栏在实际加载的扩展页面中运行。四张截图对应页面根元素横向溢出均为 0 像素。[请求摘要](journey-v090/browser-wire.json)
- [桌面 1440×900](journey-v090/desktop.png) · [移动 390×844](journey-v090/mobile.png) · [手机采集](journey-v090/capture.png) · [侧栏 360×900](journey-v090/sidebar.png)
- 合成回流使用 [绑定](journey-v090/bindings.json) 与[结果行](journey-v090/outcomes.json)，按新业务主键和冻结摘要关联。每版分配 1,000 人，A/B 支付 40/36、退款 8/1，毛支付 4.0%/3.6%，净成交 3.2%/3.5%。总成本已含保留单成本和退单损失。统计时间为合成时间，未升级商业验证状态。
- 在独立本地克隆核对差异包逐文件内容后构建镜像，运行临时容器，校验首页、0.9.0 健康状态、aa-stability、hillstrom-email-rct、单链路、比较、历史、导出、原事件重放、绑定与回流。容器已停止。[容器结果](journey-v090/container.json)

## 复现

在 PowerShell 中克隆主分支并构建本地镜像。仓库已包含示例、测试和验收记录。

```powershell
git clone --branch main https://github.com/suncityldp/TrueIntent.git TrueIntent-v090
Set-Location TrueIntent-v090
docker build -t trueintent:v090-local .
docker run --rm -p 127.0.0.1:18910:8000 trueintent:v090-local
```

打开 http://127.0.0.1:18910/ ，选择「录屏逐屏盲测」→「打开离线示例」→「检查并开始盲测」。当前工作区已有运行环境时直接参考[指南](../docs/journey-v090.md)。

实际回归命令如下。Python 使用项目 .venv。慢速组需要本机已下载的公开数据，不随仓库分发。浏览器脚本使用本地 QA 目录的 playwright-core 和 Chromium，服务地址默认 127.0.0.1:18909。没有配置独立 npm test 脚本，构建包含 tsc -b 和 vite build。

```powershell
$env:PYTHONPATH='backend'
$py='.venv/Scripts/python.exe'
& $py -m pytest -q backend/tests/test_journey_funnel.py backend/tests/test_host_judging.py backend/tests/test_isolation_leakage.py backend/tests/test_v070_scenarios.py backend/tests/test_pricing.py
& $py -m pytest backend/tests -m "not slow" -q -rs --tb=short --basetemp=.test-tmp-v090 --junitxml=.tmp/fast09.xml
& $py -m pytest backend/tests -m slow -q
& $py -m pytest backend/tests -q -rs --tb=short --basetemp=.test-tmp-v090-all --junitxml=.tmp/all09.xml
& $py -m pytest -q --tb=short backend/tests/test_journey_v090.py backend/tests/test_journey_funnel.py backend/tests/test_host_judging.py backend/tests/test_isolation_leakage.py backend/tests/test_v070_scenarios.py backend/tests/test_pricing.py --basetemp=.test-tmp-090x --junitxml=.tmp/finalx.xml
npm.cmd --prefix frontend run
npm.cmd --prefix frontend run build
node --check extensions/chrome-sidebar/sidepanel-v08.js
node --check extensions/chrome-sidebar/sidepanel.js
& $py scripts/journey_v090_demo.py
$env:NODE_PATH="$PWD\.tmp\ti-ui-qa\node_modules"
$env:CHROME_PATH="$PWD\.tmp\ti-ui-qa\chromium-1259\chrome-win64\chrome.exe"
node scripts/journey_v090_browser.cjs
git diff --check
```

git diff --check 通过，Git 提示已有部分文件会转换换行符。版本信息同步后端、前端与锁文件、Manifest 及插件，扩展权限和 CSP 沿用旧配置。未替换用户服务或生产数据。回滚时停新版服务，切回旧程序与升级前备份库，保留新版库。旧报告只读，不凭空补算。

## 验证范围

没有调用收费模型，没有接入真实客户素材或进行投放。移动覆盖 Chromium 视口和本地扫码会话，未在实体手机上扫码，未单独运行品牌 Chrome、Edge 或 iOS Safari。浏览器与后端验证了常用合成画面和人工复核路径。像素差分不能识别所有动画或短时价格变动，仍须检查候选和必要时补帧。外部宿主已有记忆无法由服务清除。未测试真实模型识别准确率、云端缓存、真人误解率或收益提升。第 12.3 节只提供试点模板。

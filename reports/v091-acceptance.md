# TrueIntent 0.9.1 合并验收

2026-12-16。两个输入提交分别为 [6514a40](https://github.com/suncityldp/TrueIntent/commit/6514a40a7376a8111723de1104718e514c66705b) 和 [f621baf](https://github.com/suncityldp/TrueIntent/commit/f621baff2c468ea9297cf775b9965d78c29bc1ad)。后者是原 v0.9.0 标签指向的提交。合并保留双方历史，未删除任一侧的受控文件。

**本地全量回归 459 项通过，0 失败，0 错误，0 跳过**，用时 439.31 秒。包含逐屏专项 32 项和跨客户端工具测试 6 项。最后补充两份技能目录的电商示例一致性检查后，客户端相关四个文件另跑 21 项通过，计数与全量重叠。唯一警告为 Starlette TestClient 使用 httpx 的弃用提醒。[测试计数](v091/tests.json)

## 合并核对

| 区域 | 处理和验证 |
|---|---|
| 工作台 | 保留购买链路报告的 journey 查询参数和五个侧栏跳转目标。直接打开内容预检草稿时接收两个标题、两条封面文案和原脚本。 |
| 浏览器扩展 | 三个工作区保留。商品页的六个实验入口、手机快传、单人单轮复制仍可用，内容运营可核对脚本并带入草稿。扩展未增加权限。 |
| MCP | 对比两次提交中的实际工具名与新进程 tools/list，24 项原工具和 14 项复核、家电与内容工具全部保留，合计 38 个不同名称。保留逐屏预检与宿主路径。 |
| 测试 | 12 个冲突文件涉及文档、版本、路由、扩展和断言。三项原名称含过时工具总数的测试沿用功能名称，仍验证版本、38 个唯一工具及实际执行。侧栏 CSP、DOM ID、接口检查覆盖 creator.js。 |
| 版本 | Python、前端、锁文件、Manifest V3、插件与 MCP 均为 0.9.1。插件和仓库内的技能说明及三份配套参考逐字节比对。 |

## 实际运行

1. **工作台与手机采集**。Chromium 160.0.8195.19 上传 25 秒合成录屏，检查实体像素遮挡、未复核阻塞、确认与运行。9 次本机替身请求的图像摘要均对应当前屏，虚拟手机号未进入请求与重开报告。键盘定位证据、复制 B、复测、下载解析 JSON 和 Markdown、刷新成功。扫码会话上传多图后，损坏图片触发 422 且旧图保留，重新选择长图成功。随后录屏返回 25 帧，默认保留 3 帧。
2. **侧栏和工作台互通**。加载实际扩展，连接本机服务，核对同一旅程的证据 ID。标题 A 的 100 元在脚本中缺失，B 的 200 元可核对。传入草稿后逐字段核对五个值。点击内容 A/B、播放预测、预测复盘、决策台与家电活动，检查对应页面、选中标签或弹窗。所有截图页面根元素横向溢出为 0 像素。
3. **实际 MCP 标准输入输出**。独立启动服务进程，完成初始化、工具清单、无效旅程预检、72 小时示例分析、预算分配、活动冻结与结算、创作者完播指标比较，共 8 次 JSON-RPC 请求。另由自动化测试核对 MCP 和 Web 结果以及复测前后的原记录。
4. **FFmpeg 与固定响应**。Windows 11、Python 3.14.3、FFmpeg 6.0。540×960 合成素材按秒抽取 25 帧，用时 0.590 秒。选用 2、11、23 秒三帧，6 个角色共 18 个 HTTP 请求，0 重试、0 缓存命中、0 OCR，整段检查用时 5.071 秒。两次独立执行同一夹具的快照和比较结果一致。
5. **容器**。本地构建并运行 Docker 镜像，核对首页、健康接口、两份原研究报告、旅程 A/B、历史、导出、重放、冻结回流、内容完播比较和 38 个 MCP 工具。合成示例的首屏绝对误差从 500 元降至 0，模拟完成差 B−A 为 +16.67 个百分点，未自动判胜。每百名分配用户的净贡献复算为 720 和 865 元。

[桌面](v091/desktop.png) · [手机](v091/mobile.png) · [采集](v091/capture.png) · [旅程侧栏](v091/sidebar.png) · [内容侧栏](v091/creator-sidebar.png) · [请求摘要](v091/browser-wire.json) · [抽帧性能](v091/performance.json) · [容器](v091/container.json) · [合成回流](v091/reconciled.json)

## 发布包复测

[侧栏 ZIP](https://github.com/suncityldp/TrueIntent/releases/download/v0.9.1/TrueIntent-sidebar-v0.9.1.zip) 共 47,803 字节，SHA-256 为 `8cfe8fc24657dc5043c84887c53d1a196b5b49580ef55966bc9ef4c56f6f6a10`。逐文件核对 Git 内容，包内 README 的仓库相对链接改为指向 v0.9.1 的完整链接。

将 `SIDEBAR_PATH` 指向解压目录。首次复测发现连接检测和设置面板点击存在时序冲突，脚本现已等待检测结果再操作。Windows 上的 Chromium 148 和 160 均完成全部业务断言，但自动化进程在关闭浏览器时出现阻塞，已手动结束相关测试任务。Ubuntu（WSL）使用 Chromium 148.0.7778.96、同一份解压包和同一脚本，连接同一台 Windows 后端，完成全部断言。五个视口检查均为 0 像素溢出，Chromium 和 Node 退出码均为 0。WSL 复测将临时浏览器配置写入内存目录 `/dev/shm`。

## 复测命令

以下为在仓库根目录执行的等价命令。先按 [README](../README.md) 安装依赖。完整慢速组需已有公开数据。浏览器端使用本机 playwright-core、Chromium 和已启动的 0.9.1 隔离服务，CHROME_PATH 指向浏览器，NODE_PATH 指向含 playwright-core 的 node_modules。录屏脚本依赖 FFmpeg，本次在临时目录运行以保留历史产物。

```powershell
$env:PYTHONPATH="$PWD/backend"
$env:PYTHONUTF8="1"
New-Item -ItemType Directory -Force .tmp | Out-Null
$env:TRUEINTENT_DB="$PWD/.tmp/check091.sqlite3"
python -m pytest backend/tests -q -rs --tb=short --basetemp=.test-tmp-091 --junitxml=.tmp/regression091.xml
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
Get-ChildItem extensions/chrome-sidebar/*.js | ForEach-Object {node --check $_.FullName}
$env:JOURNEY_URL='http://127.0.0.1:18921'
$env:JOURNEY_OUTPUT='.tmp/browser091'
node scripts/journey_v090_browser.cjs
Push-Location .tmp
python ../scripts/journey_v090_demo.py
Pop-Location
docker build -t trueintent:v0.9.1 .
```

本次使用合成业务数据、公开离线数据和本地模型替身。手机为浏览器视口与本地会话，未单独测试实体手机、品牌 Edge 和真实付费模型。示例不衡量真人购买行为或真实收益。

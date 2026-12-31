# 小红书图文的四个入口

本版下载　[浏览器侧栏](../reports/xhs-sync/TrueIntent-xhs-MV3.zip) · [Codex 插件](../reports/xhs-sync/TrueIntent-xhs-plugin.zip) · [Skill](../reports/xhs-sync/TrueIntent-xhs-Skill.zip) · [四端验收报告](../reports/xhs-sync/验收报告.md)

先在 MarketBench 根目录按[安装说明](v092-migration.md)准备后端。四个入口共用[图文流程](xhs.md)。先核对目标、入口和稿件信息，诊断后复检，按需预估并授权试读，再锁定口径、回填、校准和关联复测。未指定主要动作时选通用诊断。14 种选项包括通用诊断。盲测仅模拟读者，真实效果需核对发布后数据。

| 入口 | 如何使用 |
| --- | --- |
| 项目 MCP | 在已信任的项目根目录新开 Codex 会话。`codex mcp get trueintent --json` 查看配置。其他客户端用[配置样例](../.agents/plugins/trueintent/mcp_config.json)，工作目录选仓库根目录。 |
| Codex 插件 | 本地市场清单位于 `.agents/plugins/marketplace.json`。需要单独安装时在项目根目录依次执行 `codex plugin marketplace add .` 与 `codex plugin add trueintent@marketbench`。在项目根目录运行。已有项目 MCP 和 Skill 时可以直接用，不必重复安装。 |
| Skill | 用 `$trueintent` 指定任务。无 MCP 时把[请求示例](../.agents/skills/trueintent/references/xhs.md)的一份 JSON 存为 UTF-8，执行 `python scripts/start_mcp.py --xhs 输入.json`。支持用 `--xhs -` 从标准输入读取。 |
| 浏览器侧栏 | 先启动本机工作台。[加载整个扩展目录](../extensions/chrome-sidebar/README.md)，点击「内容运营 → 小红书图文」。只在用户点击读取时带入网页标题和选区。上传已脱敏图片后复核 OCR。修改模型、稿件或读者后重新预估和授权。 |

## 快速核对

在 Codex 中可以直接使用这段话。

> 用 $trueintent 检查小红书图文。标题是“双人陶艺共168元”，正文是“每人168元，两个人一起是336元”。先用通用诊断，指出最需要核实的原句并给改稿建议。本次不用模型试读，也不写入发布记录。

调用 `trueintent_creator_preflight`，指定 `platform=xiaohongshu`，把 `brief` 设为 `{"version":2,"objective":"general","entry":"unknown"}`。返回的 decision 应提示核实双人 336 元。省略 brief 会沿用旧版诊断结构。用 `action=catalog` 获取目标和入口。所有图文动作都在同一工具下，原有 38 个工具名称保持不变。

## 启动与数据

- MCP 和 Skill 启动器先看 `TRUEINTENT_PYTHON` 指定的解释器文件，否则依次查找项目的 `.tmp/v092`、`.venv` 和当前解释器。缺依赖时核对所选环境。标准输入输出为 MCP 保留，直接启动后等待请求属于正常行为。
- 常规工作台默认使用 8000 端口及 `data/trueintent.sqlite3`。自定义数据库时，MCP 和 Skill 的进程环境变量 `TRUEINTENT_DB` 应指向与服务相同的绝对路径。侧栏连接对应的工作台。不同数据库的历史互相不可见。
- Windows 试用可运行 `scripts\start-xhs.cmd --check` 自检，去掉参数打开试用页。试用库为 `.tmp/xhs-preview/trial.sqlite3`，侧栏需连接 `http://127.0.0.1:8019`。
- 插件包和 Skill 包只包含项目集成文件，依赖本仓库后端。扩展包解压后加载 manifest.json 所在目录。已加载的扩展需重新加载并重新打开侧栏。

## 本地回归

使用装好依赖和 OCR 的 Python 3.12、Node 20.19.5 和 Playwright Chromium。在 frontend 执行 `npm run build` 和 `npm run build:sidebar` 后回到项目根目录。以下命令使用全新输出目录、隔离数据库及本机脚本响应。

```text
python scripts/verify_xhs_sync.py .tmp/check-xhs plugin
python scripts/verify_xhs_sync.py .tmp/check-xhs skill
python scripts/verify_xhs_sync.py .tmp/check-xhs mcp
node scripts/benchmark_audit.cjs .tmp/check-sidebar xhs-sidebar
node scripts/benchmark_audit.cjs .tmp/check-web xhs
```

插件测试可附加 `--plugin 已安装插件目录`，按安装清单读取 MCP 配置并逐份比对 Skill 文件。侧栏测试可设置 `SIDEBAR_PATH` 指向解压后的文件夹。

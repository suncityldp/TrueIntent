# 小红书图文评估实施与验证

2026-12-30 · MarketBench / TrueIntent · [使用指南](../../docs/xhs.md) · [原方案](../../docs/xhs-goals-plan.md) · [验收文件清单](manifest.json)

**现在可以把一篇图文笔记从诊断、改一处复检、模拟读者试读，一直跟到发布后回填。** 当前证据支持本机工作流可用。首次接触新稿时，尤其需要编辑检查语义冲突与值得保留的段落。未取得真人编辑通过率、真实平台行为或销售数据。

## 给运营的两条试用路径

| 示例 | 做什么 | 应看到什么 |
| --- | --- | --- |
| 知识轮播 | 保持主动搜索，先选促进收藏，然后换成有效评论复检 | 收藏时前移“先检查客户端是否保留历史思考，再核对模板”。评论时保留“你用哪个框架，在哪一步出现重复？”，不再追加泛泛的提问 |
| 陶艺体验 | 看封面和标题对价格的说明，随后删去正文价格复检 | 单人 168 元和双人 336 元对应不同计价对象。删除报价仍提示原稿中的条件或事实变化。是否真的按这个价格卖须对照报价凭据 |

以上是本机[浏览器返回记录](current/browser/goals-flow.json)中的演示稿。[知识稿界面](current/browser/knowledge.png)和[门店稿界面](current/browser/consult.png)展示了实际首屏。示例不能作为技术产品表现、在售报价或服务档期的凭据。

## 交付范围

| 阶段 | 已接入 | 使用边界 |
| --- | --- | --- |
| P0 单篇诊断 | 独立选择 13 个主目标或通用诊断、5 种入口状态，补充读者、意图、顾虑与保护指标。查看首要建议、原句与页码、保留理由、标题封面备选、前后差异及文本导出 | 默认规则检查。未确认的目标不会自动锁定。离线读图提供测量和可选 OCR，须核对文字。不会替代编辑理解所有图片和隐含承诺 |
| P1 读者盲测 | 1 至 4 种读者、最多 12 张内页、自然看图或文字辅助、逐步展示、停止点、复述核对、换序和标题封面交叉比较、弃权、导出 | 预估用量后确认发送。预估为请求数及图片上界，费用取决于供应商。试读属于行为假设，不能将同一模型当作独立真人 |
| P2 图文复盘 | 手动或 CSV 补录、锁定前测和口径、记录修订、账号分组、关联复测。自然观察与随机比较分开显示 | 无自动抓取、发布或投放。随机比较仅用于已核实的等比分流、单一变化、去重二元结果。用全部合格分流人数作分母，检查窗口、门槛、区间和保护指标，条件不足暂不推荐 |
| 兼容性 | [网页](../../frontend/src/Xhs.tsx)与 [HTTP](../../backend/trueintent/xhs_api.py)、原有 MCP 单篇入口及导出共用[目标定义](../../backend/trueintent/xhs_goals.json)。旧参数仍可调用，新旧冲突会报错 | 原视频账本独立。图文记录需主动保存到当前服务数据库。MCP 复用单篇工具，未增加自动发布工具 |

## 如何解读改稿验证

每批包含 12 篇独立生成的中文合成稿。4 篇主要需核实事实，3 篇需要保留，3 篇需要修改，2 篇缺材料。先保存两条路径的完整输出、匿名 A/B 稿和顺序，再读取预先编写的答案。两名隔离上下文的模型评审分别判断每个方案，双方都接受才算通过。分歧保守计为未通过。未邀请真人编辑。评审看原稿、首要建议、备选及问题证据，不含完整交互体验和发布后结果。

**决策命中**按首要处置类别计算。**一次可用**只计算 10 篇材料可评的稿件，允许正确保留原稿或明确指出需纠正的冲突。缺材料的 2 篇单独看能否指出具体所缺，避免单靠弃权提高通过数。类别相同也可能理由不够好。

| 未用于当轮开发的输入 | 决策命中 | 旧接口可用 | 新接口可用 | 新接口具体指出缺失 |
| --- | ---: | ---: | ---: | ---: |
| [第一轮](first/scored.json) · [盲评](first/judgment.json) | 8/12 | 1/10 | 5/10 | 0/2 |
| [第二轮](second/scored.json) · [盲评](second/judgment.json) | 6/12 | 0/10 | 0/10 | 1/2 |
| [第三轮](final/scored.json) · [盲评](final/judgment.json) | 6/12 | 0/10 | 1/10 | 1/2 |
| **[最终独立验收](current/acceptance/scored.json)** · [盲评](current/acceptance/judgment.json) | **8/12** | **0/10** | **3/10** | **0/2** |

最终验收先[固定代码和评价口径](current/acceptance-plan.json)，再用 6 篇知识教程和 6 篇本地服务或活动测试。[封存输出](current/acceptance/freeze.json)后未按这 12 篇调规则。四类决策的命中分别为核实 4/4、修改 3/3、保留 1/3 和补材料 0/2。核实类别正确并不足以证明首要理由正确。

- 双方都接受的三篇分别是纠正陶艺报名价、保留完整的亲子观鸟预约信息、核对儿童入场年龄。
- 读书会已经问了可到店时段，仍被建议改成笼统的提问。冷泡茶的 8 克与 5 克冲突排到了“2 分钟”之后。视频设置稿只报数字 60 缺依据，没清楚指出和 30 帧的冲突。
- “怕生猫半小时内都能拍到正脸”的承诺没有相应样片，材料不足未被识别。棉线用量稿也没有具体要求补齐各线号用量。涉及必达保证、关键参数和名额条件时，仍需作者逐项核实。参阅[评审一](current/acceptance/judge-a.json)与[评审二](current/acceptance/judge-b.json)。

最终对照的旧接口通过数为零，不能计算提升倍数。样本较少，两次模型判断也不能替代独立真人评审。尚未衡量真实投放、节省的编辑时间或人均返工。

三轮开发样本对应不同版本，不能合并当成最终版的准确率。旧接口对照使用同轮共享的基础检查，按最相近的 save、search 或 consult 请求。旧接口没有独立入口和内页参数，因此对照反映完整使用路径的差异，无法据此归因到某条规则或换算运营收益。

### 修复回归

- 第一轮暴露时间被拆成孤立数字、资格冲突漏查、报价前提和可复用清单识别不准。第二轮暴露栏目序号、时段、星期和有序内页误报。第三轮暴露到场与预约冲突、最低成团人数、教程省略必要步骤及待确认版本。
- [第一组](current/first/scored.json)、[第二组](current/second/scored.json)、[第三组](current/final/scored.json)回归合计 36/36。对应可评稿件为旧接口 3/30、新接口 30/30，另有 6/6 缺材料任务获得具体补充建议。核对[第一组](current/first/judgment.json)、[第二组](current/second/judgment.json)、[第三组](current/final/judgment.json)的评审票。
- 首次全量回归时新版 29/30，具体补充建议 4/6。随后修正了场地未批、预约时段和记录频率的提示。只重新评审[输出变动的四篇](current/changed.json)，见[评审一](current/changed-a.json)、[评审二](current/changed-b.json)。其余 32 篇逐项核对材料、两份方案和顺序相同后复用原评审。**这些稿件已参与调试，回归中的十倍比值不能用于说明陌生稿、客户返工或成交提升十倍。**

## 工程验证

- [最终相关测试](current/current.log)覆盖诊断、改稿、封面、MCP、试读、计价、复盘和协议清单。329 项通过，732 项未选中。包含 14 种目标状态 × 5 种入口的计价保护。另有[上轮较宽范围测试](current/verified.log)314 项通过，覆盖内容运营与 MCP，范围重叠，不能相加。日志保留依赖弃用提示。
- 旧 32 对好稿与问题稿均成功区分，正确稿无风险误报。参见 [12 对](release/legacy/acceptance/results.json)、[另 12 对](release/legacy/fresh/results.json)、[8 对](release/legacy/unseen/results.json)。它们只用于回归。
- [生产构建](current/buildfinal.log)、[本机启动和 OCR 检查](current/live-start.log)、[浏览器端到端检查](current/live-browser.log)已通过。隔离 SQLite 和临时回环服务，浏览器正常完成全部断言。Windows 下关闭浏览器等待超时，守护检查确认子进程均退出，见[回执](current/browser/cleanup.json)。
- [封面测试](current/browser/flow.json)实际上传测试图并识别文字。[两位模拟读者](current/browser/readers-mobile.png)使用本地脚本响应 40 次 HTTP 请求，测试换序、交叉、授权失效、阶段隔离和导出，未请求真实推理服务。[发布结果](current/browser/outcomes-flow.json)用合成人数测试手填、CSV 补齐、保留历史和关联随机复测。[手机界面](current/browser/outcomes-mobile.png)显示 80/1000 的自然观察，未选赢家。
- 规则、输入和产物摘要见各轮 freeze.json 与总清单。测试使用本机现有 Python 3.12、Node 20 环境。未构建 Docker 镜像，未对外发布或修改平台账号。

## 复核命令

在项目根目录使用现有环境，指定未占用的输出目录。先生成预测，后评分。复核人工或模型评分时须先在输出目录准备两份按样本编号对应的 judge-a.json 和 judge-b.json。

```powershell
$env:PYTHONPATH = "$PWD\backend"
$env:TRUEINTENT_DB = "$PWD\.tmp\xg\review.sqlite3"
.\.tmp\v092\Scripts\python.exe -m pytest backend/tests -k "xhs or note_cover or review_tools" -q --basetemp=.tmp/xg/review-tests
.\.tmp\v092\Scripts\python.exe scripts/xhs_editor_audit.py freeze acceptance .tmp/xg/new-review
.\.tmp\v092\Scripts\python.exe scripts/xhs_editor_audit.py check acceptance .tmp/xg/new-review
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.tmp\pw092b"
$env:PYTHON_BINARY = "$PWD\.tmp\v092\Scripts\python.exe"
.\.tmp\node20\node_modules\node-win-x64\bin\node.exe scripts/benchmark_audit.cjs .tmp/xg/new-browser xhs
```

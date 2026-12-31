# 采集、核价与中文文案核查

本组使用快照 8618c78f520da5689ed7b2970f6c86c244d81c51 和合成商品页，未登录或修改商家页面。先运行 [原版侧栏复现](../../scripts/capture_baseline.cjs) 得到[原始输出](capture-before.json)。新增的首批 5 个测试在升级前全部返回 422，旧协议强制要求完整账本。后端实现完成后再跑新增测试、原版 CSP 与 v0.7 场景，及生成草稿的复核，共 23 个测试通过。全库结果以本次总报告为准。

| 编号 | 断言入口 | 结果 |
|---|---|---|
| A01–A02、A05 | [Node→API](../../backend/tests/test_capture_v092.py) 的 test_A01_A02_A05_A06_A07_A09_A10_B05_C01_node_to_api，读取[共用金标](../../examples/v092/amounts.json) | 原版将两种千分位分别读为 2、499 元，将定金 100 元当作整价。新版候选均为 249900 分。只有明确尾款已考虑定金且无其他调整时才计 299900 分 |
| A03–A04 | test_A03_A04、test_A03_provenance、[浏览器](../../scripts/browser_v092.cjs) | 原版将 2499 元回填账本。新版无凭证、同图 OCR、层层重命名的图源、未来凭证均不能核价。独立 2999 元与宣传价相差 50000 分 |
| A06–A07、A09–A10 | [侧栏与断网脚本](../../scripts/capture_v092.cjs)、test_A09、浏览器 | 原版切至 3599 元商品仍携带另一商品的 2499 元账本。新版按平台、店铺、商品、规格、地区、活动、资格与服务区分，重新采集同范围恢复 2999 元的证据。SPA 导航、切标签、延迟响应、模拟后台代次变化、载入合成示例及离线留稿均有断言 |
| A08 | test_A08、test_A08_generated_claims、浏览器 E2E-1 | 不提供证据时无可用 B 稿。基础安装免费不能扩大为全部免费，新增无理由退换也会拦下。经独立核价可重建仅含 2999 元的修订稿 |
| B01–B04 | 浏览器逐一载入[八份本地页面](../../examples/v092/platforms) | 京东 3299 元与延迟出现的 2999 元券层分栏，推荐 99 元排除。天猫 1999 元起与 2299、2899 元规格分离。抖音排除其他商品浮层。拼多多 2199 元单买、1999 元拼单分别保留，19 元配件和 1599 元缺货款不参加最低价 |
| B05–B07 | Node 脚本与浏览器 | 不同套装不计算倍率。同范围 2500/2000 得到 1.25。缺层、遮罩、未知总数、超时、观察器释放、隐藏文本和签名链接有断言。自然逐屏只带当前可见文字，不带矩阵历史 |
| C01–C05 | test_A01_A02_A05_A06_A07_A09_A10_B05_C01_node_to_api、test_C02_C05 | 全角等 4 种写法均得 249950 分，2 个畸形金额保留为格式问题。赠品、否定全包及基础免费另收费不误报。价格低报与免费服务冲突保留 3 个标签、2 个问题 |
| C06–C08 | test_C06、test_C07、test_C08 | 金额、计量单位和超长条件分别核对。分期不当作全款，1 分低报保留。会员、领券和交旧按三态与或关系求值 |
| K02、K06、K07，E2E-1、E2E-2 | test_K02_K07_scan_mcp、浏览器 | 360、390、1440 像素的 MV3 侧栏页面键盘操作，真实后端 15 次扫描。工作台重算导出的侧栏报告，结果逐字段一致。空调工作台实点、下载和切换资格验证 3060 元、3180 元、预算缺口 60 元，不符合补贴 3600 元，未知显示两个情景 |

## 复跑与边界

在仓库根设置隔离的 TRUEINTENT_DB 与 PYTHONPATH=backend，执行 `python -m pytest backend/tests/test_capture_v092.py backend/tests/test_journey_funnel.py::test_chrome_sidebar_v08_parity_and_csp backend/tests/test_v070_scenarios.py backend/tests/test_variant_generation.py backend/tests/test_ssr_diagnostics.py::test_draft_fact_audit_flags_price_undercut_and_unverified_claims --basetemp=<新建专用路径>`。安装前端锁文件指定的 Playwright 和 Chromium 并构建前端后，运行 `python scripts/verify_v092.py --suite browser --out reports/v092`。Windows 若浏览器退出句柄阻塞，脚本只清理本次独立 profile 对应的子进程，记录见[浏览器回执](abc-browser.json)与[清理回执](abc-cleanup.json)。

实现见[侧栏采集](../../extensions/chrome-sidebar/capture-v092.js)、[核查服务](../../backend/trueintent/scan_v2.py)、[工作台](../../frontend/src/ComplianceCheck.tsx)和[操作说明](../../extensions/chrome-sidebar/README.md)。新扫描显式使用 scan_version=2。旧协议保留历史规则，不将旧风险分转成新版核价状态。扩展通过开发者模式实际装载，测试操作扩展自带的侧栏页面，未点击浏览器原生工具栏。后台重启用运行代次变化模拟。新采集按用户动作观察开放的图层，不能用未出现的规格推断完整商品矩阵。服务端能核对已声明的凭证标识、范围、来源链、修订冲突和时间，无法从匿名编号判断凭证真伪。仍需授权实页和独立凭证验证现场效果。

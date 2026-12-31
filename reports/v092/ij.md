# 活动与结算回归记录

基线 `8618c78f520da5689ed7b2970f6c86c244d81c51`。修复前先执行原协议经济试验及 v2 输入断言。历史原例、商补翻转、单改部分退款拒绝的基线断言通过，两个 v2 入口测试因旧接口返回 422 失败。原程序只计算经济选择，不能将旧 pick 解读为投放许可。

在 Windows Python 3.12.10 隔离环境中运行 [实测命令和节点统计](ij.json)，含活动、逐屏回填、工具及旧模型关联快速回归，102 项通过，0 失败，0 跳过，1 项慢测试未选择。新增 34 个活动节点与 3 个现场脚本自检节点均通过。49 条警告来自 Starlette TestClient 与 scikit-learn 弃用提示。单独 TypeScript 检查和新增脚本 Ruff 检查通过。完整项目回归另见总报告。

| 编号 | 实现与节点 | 实测 |
|---|---|---|
| I01–I03 | campaign_v2.decide，test_I01_I02_I03_economic_and_release_are_separate | A 3 人，B 2 人。每千分配用户预计净贡献 A 24,053.33 元、B 123,480 元。A 额外商补从 300 改 50 元后为 160,720 元，经济首选改为 A，测试候选仍为 B。单换文案只转移风险 |
| I04 | sensitivity，test_I04_sensitivity | 11812、11813 分商补对应 A 每千人 123,481.07、123,475.60 元。双方合格且区间可翻转时无测试首选 |
| I05–I06 | review，test_I05_*、test_I06_integrity | 双拦截、双待核、平局、视觉、改稿、情景差异、缺成本、未来凭证、旧锁复用和名单异常均已覆盖 |
| J01–J03 | campaign_events._order，test_J01_* 至 test_J03_* | 支付 3299 元、部分退 100 元后留存 1 人，顾客净付 3199 元。仅价保时平台补足与商家自担差 100 元。重复事件幂等、超退拒绝 |
| J04–J05、J08 | campaign_outcomes、business_reconcile、journey_business，test_J04_*、test_J05_* | 支付 10 人，2 人部分退，1 人全退，留存 9/100。仅知 3 人退款无法推导留存。660 元净贡献对应每千分配 6600 元、每百分配 660 元、每百访客 825 元 |
| J06–J07 | event_index、reconcile_events，test_J06_*、test_J07_* | D3 部分退保持 open，D14 全退，D15 调整另列。名单、锁、方向、事件时间、二次支付、跨行分摊逐项拒绝或核对 |
| E2E-5 | test_E2E_5_freeze_settle_replay_mcp_cli、scripts/campaign_v092_browser.cjs | HTTP、CLI、MCP 金额与摘要一致，原锁字节不变。[浏览器记录](ij-browser.json) 覆盖 360、390、1440 宽度、工作台改成本、下载锁档、导入并核对部分退、价保与回退，另验证匿名试验页一次分配及导出 |

所有节点位于 [活动测试](../../backend/tests/test_campaign_v092.py)，示例见 [合成快照与结算金标](../../examples/v092/campaign-golden.json)，操作步骤见 [协议说明](../../docs/v092-campaign.md)。仅支持同日完整随机分配与每人一次支付，D3 预测没有学习部分退款金额和价保变化。事件幂等按一次提交的完整文件及同一锁重放校验，调用者须独立保管活动全量文件与其历史版本。凭证真实性、来源独立性与脱敏仍须人工确认。

## 现场与真人验证

[脚本自检](../../backend/tests/test_field_v092.py) 使用构造文件核对冻结顺序、样本数、独立标注、误差与未知计数，不是现场样本。[未提供清单的现场命令](field-without-manifest.json) 退出 2。现场授权页面、独立收银凭证、复核人标注与真人记录均未提供，实际商业效果、真实召回和人群阈值未经验证。模板与重跑条件见 [现场规范](../../docs/v092-field.md)。

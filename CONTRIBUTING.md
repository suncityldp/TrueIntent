# Contributing to TrueIntent

感谢对 TrueIntent 的关注与贡献！本项目致力于建立**可复现、可审计、科学诚实**的 AI 消费者模拟与营销转化校准基准。

## 核心工程与科学原则

1. **三层状态严格分离**：永远不要把“工程跑通”混同为“科学有效”或“商业有效”。合成演示数据必须明确标注 `SYNTHETIC_DEMO` / `exploratory`。
2. **数据许可与隐私合规**：
   - 严禁提交公司内部未授权数据、真实用户 PII、模型密钥或限制再分发的第三方原始数据文件（`data/` 目录默认已在 `.gitignore` 中忽略）。
   - 新增公开基准时，须登记官方来源 URL、许可协议、冻结 SHA-256 哈希及一键复算命令。
3. **禁止数据泄漏**：所有预测特征（含 AI 特征 `feature_available_at`）必须严格早于统计开始日期 `measurement_start`；留出测试集只用于独立复算，不得用于回选模型。

## 本地开发与测试

```bash
# 1. 运行后端快速回归测试（约 45 秒）
PYTHONPATH=backend pytest backend/tests -m "not slow" -q

# 2. 运行前端类型检查与构建
cd frontend && npm run build
```

欢迎提交 Issue 或 Pull Request：
- 新的公开数据集适配与独立复算器；
- 中文 / 多语种 SSR 锚点与向量模型诊断报告；
- 更低门槛的工作台交互与可视化改进。

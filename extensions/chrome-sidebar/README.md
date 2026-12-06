# TrueIntent Chrome / Edge 侧边栏扩展（v0.6.0）

在京东、天猫、Amazon 等任意商品详情页、小红书/公众号创作页或招聘岗位页，一键抓取页面文案、**首屏视口截图（直传 `/api/materials/upload` 供 VLM 视觉分析）**、主图轮播与价格/促销券标浮层，直连本地或自建 TrueIntent 后端（默认 `http://127.0.0.1:8000`），运行**刺激-真值物理隔离**、**双盲对称配对（`counterbalanced_pairwise`）**、6 人分层挑刺与犹豫顾客 What-if 追问。

## 3 步加载方式（Manifest V3）

1. 先启动 TrueIntent 后端服务（本地 `scripts\start-trueintent.ps1` 或 `docker compose up`）；
2. 在 Chrome 或 Edge 地址栏打开 `chrome://extensions`（或 `edge://extensions`），打开右上角 **开发者模式**；
3. 点击 **加载已解压的扩展程序**，选择本目录 `extensions/chrome-sidebar`，点击浏览器工具栏图标即可唤出侧边栏。

## v0.6.0 新增能力

- **首屏视口截图直传 VLM**：通过 `chrome.tabs.captureVisibleTab` 捕获当前所见即所得首屏截图并上传到 TrueIntent 后端素材库；
- **多平台商详结构化提取**：自动提取京东、天猫、Amazon 等页面的主图轮播、促销标签与价格/券后浮层；
- **高级实验协议开关**：侧边栏直接支持开启刺激/真值隔离（`isolate_ground_truth`）与双盲顺序对冲成对比较（`counterbalanced_pairwise`）。

# TrueIntent Chrome / Edge 侧边栏扩展原型

在任意商品详情页、小红书/公众号创作页或招聘岗位页，一键抓取页面文案，直连本地或自建 TrueIntent 后端（默认 `http://127.0.0.1:8000`），秒级生成 6 人分层挑刺团对比方案 A/B，并支持免向量 Direct Likert 模式与犹豫顾客 What-if 追问。

## 3 步加载方式（Manifest V3）

1. 先启动 TrueIntent 后端服务（本地 `scripts\start-trueintent.ps1` 或 `docker compose up`）；
2. 在 Chrome 或 Edge 地址栏打开 `chrome://extensions`（或 `edge://extensions`），打开右上角 **开发者模式**；
3. 点击 **加载已解压的扩展程序**，选择本目录 `extensions/chrome-sidebar`，点击浏览器工具栏图标即可唤出侧边栏。

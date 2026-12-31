# TrueIntent（真意）

**中文** · [English](README.en.md)　｜　[启动](#启动) · [验证结果](#验证结果) · [浏览器与智能体](#浏览器与智能体)

![TrueIntent 真意](docs/assets/trueintent-hero.png)

TrueIntent 是一套可以在本地运行的电商与内容实验工作台。上线前，检查顾客会怎样理解「免费安装」、观众能否在开头看到标题承诺的结果。上线后，用支付、退款、完播和关注数据，检验当初的判断。

**v0.9.2 · 从宣传价到真实支出**　首页打开「优惠与实际支出 → 加载空调示例」，可看见今天需付 3,060 元，发生钻孔后累计 3,180 元。切换补贴资格再核算。侧栏采集与核价分离，逐屏新增独立 OCR 审计和 v3 特征，活动报告分列经济首选和可测试版本。合成示例仅供内部核查。

[从零启动、离线 OCR 与回退](docs/v092-migration.md) · [工作台、协议和隐私](docs/v092-contracts.md) · [逐屏训练](docs/v092-journey.md) · [D3/D14](docs/v092-campaign.md) · [验收记录](reports/v092/acceptance.md) · [现场数据要求](docs/v092-field.md)

**v0.9.1 · 录屏逐屏盲测**　首屏写着到手 2,499 元，结算时才说要交旧机。没有旧机的顾客会在哪一步发现自己得付 2,999 元？从工作台进入「录屏逐屏盲测」，点「打开离线示例」即可逐屏核对，复制 B 提前写明资格，再导出修改单。示例使用合成画面与固定回答，无需密钥。[操作和接口](docs/journey-v090.md) · [合并验收](reports/v091-acceptance.md) · [逐屏测试](reports/v090-acceptance.md) · [版本变化](CHANGELOG.md)

| 电商运营 · 哪些方案值得继续测？ | 内容运营 · 哪一版带来更多完整观看？ |
| --- | --- |
| [![方案决策台，空调安装服务的复核名单与覆盖率](docs/assets/review-workspace.png)](docs/assets/review-workspace.png) | [![标题与封面 A/B，从曝光到关注逐项比较](docs/assets/creator-comparison.png)](docs/assets/creator-comparison.png) |
| 退款还没结束时，比较多留一个候选和再等一天各有什么价值。 | 在同一批曝光用户中，追踪点击优势从哪一步开始消失。 |

两张图均来自内置模拟示例。[启动后](#启动)无需配置模型就能复现。本文对应[开发分支与草稿 PR #1](https://github.com/suncityldp/TrueIntent/pull/1)。

## 小红书图文笔记

打开 **内容运营 → 小红书笔记**。点「知识轮播」，把主要目标从「促进收藏」改成「有效评论」再复检，比较开头和结尾的建议。点「陶艺体验」，看怎样核对每人 168 元和双人 336 元。两个示例的基础诊断都无需模型。

插件、项目 Skill、MCP 和浏览器侧栏支持同一套图文诊断、试读、发布回填与复测。[入口、安装与验证](docs/xhs-sync.md)

- **笔记诊断**　贴标题和正文即可通用检查。也可指定 13 个目标中的一项，另选读者从哪里看到笔记。支持封面与最多 12 张内页，核对原文和图片，再看先改什么、该保留什么。
- **读者盲测**　按人群逐页试读，调换原稿和修改稿的顺序再比较。可先预估调用量，确认后才向指定模型发送脱敏材料。
- **图文复盘**　手填或导入 CSV 核对发布后的实际结果。自然发布可找线索，合格的随机分流才用于判定胜者。

[上手与接口](docs/xhs.md) · [怎样试读](docs/xhs-panel.md) · [复盘与判定条件](docs/xhs-outcomes.md)

## 电商运营

### 会员已经领券，为什么还要多付 200 元？

首页或免模型快扫打开 **分人群核价 → 试用会员价案例**。顾客是会员，已经领券，未交旧机。页面承诺 2,299 元，收银显示 2,499 元。切换到已交旧，才能看到 2,299 元的另一张模拟凭证。

粘贴自己的同款价格段，可以先看需要核对哪些人，再录入各组的独立收银凭证。保留活动承诺就下载收银复核单。若确认收银规则正确，可修改价签并检查是否遗漏非会员或抬高其他人原有的优惠价。合成案例不代表真实订单。

[操作与接口](docs/offer-check.md) · [模拟凭证](examples/offer-check/demo.json) · [业务复盘与对照](reports/offer-check/review.md)

### 整批商品上架前，先改哪几页？

从首页打开 **批量上架核查**，点击「试跑 24 条合成样例」。优先查看来源冲突和宣传低报，选择左侧记录后核对右侧凭证、原文和建议稿。新增或删除条款后，点「按原凭证复检」。修改单保留原件结论与复检结果，实际页面改动后还需重新采集。

支持一次导入 1–200 份 v2 侧栏报告和核价单，也能用 [页面表](examples/audit/pages-template.csv) 及 [独立凭证表](examples/audit/proofs-template.csv) 按交易范围核对。无模型调用。只导入授权且脱敏的材料，关闭前下载 JSON 以便复查。

[操作及 API](docs/batch-audit.md) · [双表字段与样例](docs/audit-tables.md) · [本机复盘与测量](reports/audit/review.md)

### 只过了三天，五个方案要留几个？

打开「方案决策台」，选择 **72 小时 → 空调 · 安装服务**。在五个方案里，「基础安装免费」已有 32 人支付、6 人退款，「明示加价清单」有 25 人支付、2 人退款。两版获得的点击量不同，后续还可能发生退款。

决策台用首日点击和截至观察时点的支付、退款，估计首日点击中有多少能在 14 天内转化为未退款的订单。默认保留两项。示例中，**名单包含最终第一名的估计概率为 88.7%**。把鼠标移到第三个名额上，预估覆盖率升至 95.6%，越过了 90% 的目标线。

- **换成自己的数据**。在「导入数据」下载两份 CSV 表头，分别填入结果已满 14 天的历史点击和当前候选快照。可比较 24 小时、72 小时和 7 天的判断，或导出名单到浏览器侧栏。[字段与名额策略](docs/review-budget.md)
- **核算活动收益**。进入「家电活动盲测」，第 3 天锁定模型与基线各自选出的版本，第 14 天导入结算。按每千名分流用户计算净贡献，纳入补贴、安装和逆向物流等成本，比较两种选法各损失了多少。[盲测流程](docs/campaign.md) · [第 3 天样例](frontend/public/campaign-demo.json) · [第 14 天样例](frontend/public/settlement-demo.json)

### 上线前，找到值得改的一步

| 工作台入口 | 可以做的实验 |
| --- | --- |
| 促销承诺核查 | 把顾客看见的优惠和实际资格、到手价、收费项目逐项对照。先用规则检查遗漏，再让模拟顾客试读，查看哪些收费条件容易被漏读或误算。[安装案例](docs/installation-audit.md) |
| 文案与海报 A/B | 让同一批模拟顾客按不同顺序看两版素材，比较偏好，追问犹豫者还缺什么信息。 |
| 竞品货架 | 将 2–6 件商品放在同一货架，轮换位置，允许顾客全部不选，观察选择份额和放弃原因。 |
| 新品与定价 | 比较功能组合，用阶梯报价找出购买意愿明显下滑的价位，或用 Van Westendorp 四问估计可接受价格区间。 |
| 购买链路 | 导入分步截图、长图或录屏。逐屏展示商品页、规格选择与结算页，找出加价出现在哪一步、顾客何时放弃。 |
| 真实数据校准 | 导入历史业务数据，按组隔离训练和检验样本，对照预测与实际净转化。[数据格式](docs/data-contract.md) · [合成样例](examples/open-source-synthetic-business-demo.csv) |

模拟顾客的选择和解释用于提出改稿假设。要测量改稿带来的增量，需要在业务平台随机分流，再把结果导入 TrueIntent 复盘。

## 内容运营

### 多了 750 人点击，为什么还选 A？

打开「内容运营 → 标题与封面 A/B」，保留默认主指标「完播人数 / 曝光人数」，点「比较两版」。示例中两版各曝光给 30,000 人。

| 指标 | A · 原版 | B · 新版 | B 相比 A |
| --- | ---: | ---: | ---: |
| 点击 | 2,400 人（8.00%） | 3,150 人（10.50%） | +750 人 |
| 留存至第 5 秒 | 2,010 人（6.70%） | 1,850 人（6.17%） | −160 人 |
| 完播 | 1,520 人（5.07%） | 1,160 人（3.87%） | −360 人 |
| 关注 | 95 人 | 64 人 | −31 人 |

每项都以去重曝光人数为分母。**每曝光给 1,000 人，B 比 A 少 12 人看完**，95% 差值区间为少 8.7 至 15.3 人。以完播为目标选 A，以点击为目标选 B。实际实验应在分流前定好目标。点击优势在第 5 秒已经消失。下一轮可以固定标题和封面，只把实测结果提前到开头，验证完播能否改善。

### 从选题到复盘

1. **发布前评估**。填入标题、封面大字和脚本，检查数字与承诺有没有依据，导出 16:9 或 3:4 封面。接入视觉模型后，可交换展示顺序做[封面盲评](docs/creator-vision.md)，或[联合检查标题、封面和前 30 秒](docs/creator-joint.md)。[改稿示例](docs/preflight.md)
2. **预测与复盘**。只改标题、封面或开头中的一项。发布前锁定主指标与判断，在平台按用户 1∶1 随机分流，满 7 天后导入汇总 CSV，核对哪些预测出错。无需绑定平台账号。[实验记录与回填](docs/creator-ledger.md)
3. **播放预测与回测**。导入 B 站、抖音或小红书的作品历史，按平台、账号和内容形式分开计算。用发布满 24 小时的播放量估计第 7 天或第 30 天播放量，按时间回测过去的预测误差。[操作说明](docs/creator.md) · [示例 CSV](frontend/public/creator-demo.csv)

## 验证结果

| 问题 | 数据与结果 | 对产品的影响 |
| --- | --- | --- |
| 退款未结束时，怎样估计净转化？ | [CASCADE 历史回放](docs/delayed-matched.md)包含 29,651 次入选点击。训练和评估使用相同筛选条件后，72 小时预测的 14 天净率加权平均绝对误差从 1.516 降至 1.268 个百分点。 | 预测后续退款时，简单总体模型与分层模型表现接近。样本中高退款用户占比偏高，家电活动需单独校准。 |
| 复核名额应该自动分配吗？ | [72 小时复核](docs/review-budget.md)中，两种策略各用 128 个名额。固定每组两项覆盖了 64 组中的 46 组赢家，自适应覆盖 45 组。 | 默认每组两项，可自行比较其他预算。 |
| 更复杂的模型更会选标题吗？ | [Upworthy 英文同图标题实验](docs/creator-joint.md)有 1,220 组通过分流检查。小型神经网络相对字符与词语岭回归的点击收益差为 −0.0021 个百分点，95% 区间为 −0.0142 至 +0.0096。 | 未见明确增益，保留原策略。该实验只检验英文标题。 |

目前仍需在独立的真实家电活动和创作者账号上做前瞻随机实验，验证净贡献和完播增量。[评估协议](docs/evaluation-protocol.md) · [实验索引](docs/experiment-results.md) · [回归测试与不变量](docs/codex-reliability.md)

## 启动

先获取包含上述功能的分支。Docker 和本机安装任选一种。

~~~bash
git clone --branch codex/trueintent-measurement-reliability https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
~~~

**Docker Compose**

~~~bash
docker compose up --build
~~~

<details>
<summary>Windows 本机安装 · PowerShell</summary>

准备 Python 3.12 和 Node.js 22.12+。在仓库根目录执行。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
powershell -ExecutionPolicy Bypass -File .\scripts\start-trueintent.ps1
~~~

如需用手机扫码上传购买链路，在可信局域网内为最后一条命令追加 `-Lan`。

</details>

<details>
<summary>macOS / Linux 本机安装</summary>

准备 Python 3.12 和 Node.js 22.12+。在仓库根目录执行。

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHONPATH=backend python -m uvicorn trueintent.api:app --host 127.0.0.1 --port 8000
~~~

</details>

打开 [工作台](http://127.0.0.1:8000) · [API 文档](http://127.0.0.1:8000/docs) · [健康检查](http://127.0.0.1:8000/api/health)。默认仅监听本机，实验记录保存在 `data/trueintent.sqlite3`。

**按需连接模型**。在「模型设置」填写兼容 OpenAI 的接口地址、模型名和所需密钥。以宿主机上的 LM Studio 为例，本机运行填 `http://127.0.0.1:1234/v1`，Docker 运行填 `http://host.docker.internal:1234/v1`，并确保容器可访问该服务。图片实验需开启读图并选择支持多图的模型。

**素材去向**。使用外部模型时，提交评估的文案和图片会发往配置的服务。评估视频前 30 秒时，浏览器在本地抽帧，只发送选中的帧、封面和相关文字。需要隔离处理的活动可使用[离线盲测命令](docs/campaign.md)。

## 浏览器与智能体

- **Chrome / Edge**。在扩展管理页开启开发者模式，加载已解压的 [extensions/chrome-sidebar](extensions/chrome-sidebar)。在「内容运营」读取当前页标题和选区，检查两版脚本依据，再把草稿带到工作台评估封面和前 30 秒。「页面实验」可抓取商品页，「方案复核」可导入名单或打开家电盲测。[侧栏指南](extensions/chrome-sidebar/README.md)
- **MCP**。安装后端依赖后，在项目根目录用 `python -I -X utf8 scripts/start_mcp.py` 启动。Codex 的项目配置已提供此入口。0.9.2 提供 38 个工具，覆盖电商、延迟反馈、家电结算和内容运营。电商盲测支持宿主代评。要与 Web 共享复盘记录，两端使用同一个 `TRUEINTENT_DB`。[配置样例](.agents/plugins/trueintent/mcp_config.json) · [工具列表](.agents/skills/trueintent/references/workspace.md) · [智能体指南](.agents/skills/trueintent/SKILL.md)

## 许可与贡献

源码采用 [PolyForm Noncommercial 1.0.0](LICENSE)。商业使用需事先取得书面授权，联系 [suncityldp@icloud.com](mailto:suncityldp@icloud.com)。[版权声明](NOTICE) · [贡献与数据规范](CONTRIBUTING.md)

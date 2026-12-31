# TrueIntent

[中文](README.md) · **English**　｜　[Setup](#setup) · [Evidence](#evidence) · [Browser and agent integrations](#browser-and-agent-integrations)

![TrueIntent](docs/assets/trueintent-hero.png)

**Xiaohongshu image notes**. Open 内容运营 → 小红书笔记 or use `#creator/xhs`. Try the 知识轮播 example and switch from saves to substantive comments to see how the advice changes.

- **笔记诊断** checks the title, cover, body and up to 12 additional pages without a model. Start with a general review or choose one of 13 goals. Select the traffic entry point separately.
- **读者盲测** simulates readers page by page and compares two drafts in both orders. Estimate requests locally, then confirm before sending redacted material to your configured model.
- **图文复盘** records actual post outcomes manually or by CSV. Natural traffic supports descriptive comparisons. Only eligible randomized tests can produce a winner.

[Guide and API](docs/xhs.md) · [Reader tests](docs/xhs-panel.md) · [Outcome tracking](docs/xhs-outcomes.md)

**Can a customer actually get the advertised price?** Open 分人群核价 and choose 试用会员价案例. Compare each stated total with independent checkout evidence for the same item and combination of membership, coupon and trade-in status. Export a checkout checklist or verify a revised price block. [Guide](docs/offer-check.md) · [Synthetic example](examples/offer-check/demo.json) · [Validation and limitations](reports/offer-check/review.md)

**Pre-launch batch review**. Open 批量上架核查 on the home screen and try the 24 synthetic examples. Import up to 200 v2 scan or quote files, or match a CSV of public claims to a separate CSV of checkout evidence. Review flagged pages, edit suggested copy, rerun the checks and export a CSV work order or a JSON archive. This local workflow requires no model key. [Guide and API](docs/batch-audit.md) · [CSV fields](docs/audit-tables.md) · [Local test report](reports/audit/review.md)

TrueIntent is a local workspace for e-commerce and creator experiments. Before launch, check what shoppers might expect from “free installation” or whether a video delivers on its headline. After launch, test those predictions against payments, refunds, completed views and follows.

**v0.9.2 · What is due today?** Open 优惠与实际支出 on the home screen, then 加载空调示例. The synthetic AC costs CNY 3,060 at checkout and 3,180 with drilling. Change eligibility to compare scenarios. Page captures require independent price evidence. Campaigns distinguish economic rank from test eligibility. No merchant or human validation is implied.

[Install, local OCR and rollback](docs/v092-migration.md) · [Contracts](docs/v092-contracts.md) · [Journey v3](docs/v092-journey.md) · [Campaign events](docs/v092-campaign.md) · [Local acceptance](reports/v092/acceptance.md) · [Field protocol](docs/v092-field.md)

Use Python 3.12 and Node 20.19.5. Install with `python -m pip install -c backend/constraints-v092.txt -r backend/requirements.txt -r backend/requirements-ocr.txt`, then `npm --prefix frontend ci` and `npm --prefix frontend run build`. Set PYTHONPATH to backend and TRUEINTENT_DB to a fresh path. Run `python -m uvicorn trueintent.api:app --host 127.0.0.1 --no-access-log`. OCR runs on the service host after redaction. Prepare Chromium and a local Docker image as described in the migration guide before running `python scripts/verify_v092.py --suite all-offline --out reports/v092`. Omit the OCR requirements for a manual-only installation. Existing v1/v2 records retain their original interpretation.

**v0.9.1 · Screen-by-screen review**　A listing shows CNY 2,499. Only checkout mentions the trade-in requirement. When does a shopper without an old appliance realize the price is CNY 2,999? Select **录屏逐屏盲测 → 打开离线示例**, check the evidence, copy A to B, disclose eligibility up front and export the comparison. The offline example uses synthetic screens and fixed answers. No API key is needed. [Guide](docs/journey-v090.md) · [Integration checks](reports/v091-acceptance.md) · [Journey checks](reports/v090-acceptance.md) · [Changes](CHANGELOG.md)

| Commerce · Which offers deserve another test? | Creators · Which version gets more people to finish? |
| --- | --- |
| [![Shortlist and estimated coverage for installation offers](docs/assets/review-workspace.png)](docs/assets/review-workspace.png) | [![Two variants compared from exposure through follow](docs/assets/creator-comparison.png)](docs/assets/creator-comparison.png) |
| Compare the value of keeping another candidate with the cost of waiting for refunds to settle. | See where a headline's click advantage disappears as viewers progress through a video. |

Both screenshots use built-in synthetic examples. [Start the app](#setup) to try them without a model or API key. This guide covers the [development branch in draft PR #1](https://github.com/suncityldp/TrueIntent/pull/1). The interface is in Chinese.

## Commerce

### Three days in, how many of five offers should you keep?

Open the decision workspace (方案决策台) and select **72 小时 → 空调 · 安装服务**. The free basic installation offer has 32 payments and 6 refunds. The offer that lists extra charges up front has 25 payments and 2 refunds. The two offers received different numbers of clicks, and more refunds may arrive.

TrueIntent uses first-day clicks and the payments and refunds observed so far to estimate the share of clicks that lead to a payment with no refund within 14 days. The default two-slot shortlist has an **estimated 88.7% chance of including the eventual winner**. Preview the third slot on the chart to see coverage rise to 95.6%, above the 90% target.

- **Use your own data.** Download both CSV templates from 导入数据. Supply historical clicks with a full 14 days of follow-up and a current snapshot by candidate. Review decisions at 24 hours, 72 hours or 7 days, then export the shortlist to the browser sidebar. [CSV fields and review budgets](docs/review-budget.md)
- **Measure the financial impact.** In the appliance campaign study (家电活动盲测), lock the forecast and the baseline choice on day 3. Import settlement data on day 14. Compare how much net contribution each choice left on the table per 1,000 assigned users, including non-buyers. Costs include subsidies, installation and reverse logistics. [Study guide](docs/campaign.md) · [Day 3 example](frontend/public/campaign-demo.json) · [Day 14 example](frontend/public/settlement-demo.json)

### Find what to change before launch

| Workspace | What you can test |
| --- | --- |
| Offer review · 促销承诺核查 | Compare visible promises with eligibility, final prices and fees. Run the rule check, then see which fees simulated shoppers overlook or miscalculate. [Installation audit](docs/installation-audit.md) |
| Copy and artwork · 文案与海报 A/B | Show both variants to the same simulated shoppers in counterbalanced order. Ask hesitant shoppers what information they still need. |
| Competitive shelf · 竞品货架 | Rotate 2–6 products through different positions. Allow shoppers to reject every option and inspect why they walked away. |
| Concepts and pricing · 新品与定价 | Compare feature bundles, test a price ladder for sharp drops in willingness to buy, or estimate an acceptable range with four Van Westendorp questions. |
| Purchase journey · 购买链路 | Import screenshots, a scrolling capture or a recording. Reveal one step at a time to locate unexpected charges and abandonment between product selection and checkout. |
| Calibration · 真实数据校准 | Import business history, keep training and evaluation groups separate, and compare predicted net conversion with observed outcomes. [Data contract](docs/data-contract.md) · [Synthetic CSV](examples/open-source-synthetic-business-demo.csv) |

Use simulated choices and explanations to decide what to change. To measure the effect of that change, randomize users on your platform and import the results for review.

## Creators

### Why choose A when B got 750 more people to click?

Open 内容运营 → 标题与封面 A/B. Keep completions per exposed user (完播人数 / 曝光人数) as the primary metric and click 比较两版. Each variant reached 30,000 people in the example.

| Unique users | A · Original | B · Challenger | B minus A |
| --- | ---: | ---: | ---: |
| Clicked | 2,400 (8.00%) | 3,150 (10.50%) | +750 |
| Watched to 5 seconds | 2,010 (6.70%) | 1,850 (6.17%) | −160 |
| Finished | 1,520 (5.07%) | 1,160 (3.87%) | −360 |
| Followed | 95 | 64 | −31 |

Every rate uses unique exposed users as its denominator. **For every 1,000 people reached, 12 fewer finished with B** (95% interval of 8.7 to 15.3 fewer). A wins on completions and B wins on clicks. Choose the primary metric before assigning users. The click advantage had already disappeared by the five-second mark. For the next test, keep the title and thumbnail fixed and move the benchmark result into the opening to see whether more viewers finish.

### From draft to follow-up

1. **Review before publishing (发布前评估).** Check numbers and claims in the title and thumbnail against the script. Export 16:9 or 3:4 artwork. A vision model can [review thumbnails in both orders](docs/creator-vision.md) or [check the title, thumbnail and first 30 seconds together](docs/creator-joint.md). [Editing example](docs/preflight.md)
2. **Lock and review (预测与复盘).** Change only the title, thumbnail or opening. Lock the primary metric and prediction in advance, randomize users 1:1 on the platform, then import the seven-day aggregate CSV to review misses. No platform account connection is required. [Experiment records](docs/creator-ledger.md)
3. **Forecast views and backtest (播放预测与回测).** Import past posts from Bilibili, Douyin or Xiaohongshu. TrueIntent separates platforms, accounts and formats, forecasts day 7 or day 30 views from the first 24 hours, and tests past forecasts in chronological order. [Guide](docs/creator.md) · [Example CSV](frontend/public/creator-demo.csv)

## Evidence

| Question | Historical result | Decision |
| --- | --- | --- |
| How should we estimate net conversion before refunds settle? | Across 29,651 eligible clicks in the [CASCADE replay](docs/delayed-matched.md), applying the same filters to training and evaluation reduced click-weighted mean absolute error for the 72-hour forecast of 14-day net conversion from 1.516 to 1.268 percentage points. | The pooled and stratified models performed similarly on subsequent refunds. CASCADE oversamples users with high refund rates, so appliance campaigns need separate calibration. |
| Should the review budget adapt automatically? | In the [72-hour replication](docs/review-budget.md), each policy spent 128 slots. Two slots per group retained the winner in 46 of 64 groups. Adaptive allocation did so in 45. | Keep two slots per group by default and let users compare other budgets. |
| Does a more complex model pick better headlines? | In [1,220 Upworthy tests](docs/creator-joint.md) with identical images and valid traffic splits, the small neural network's click gain relative to character-and-word ridge regression was −0.0021 percentage points (95% interval −0.0142 to +0.0096). | No clear gain. The default stays unchanged. This test covered English headline text only. |

Incremental net contribution and completed views still need prospective randomized tests on independent campaigns and creator accounts. [Evaluation protocol](docs/evaluation-protocol.md) · [Experiment index](docs/experiment-results.md) · [Regression tests and invariants](docs/codex-reliability.md)

## Setup

Clone the branch containing these features, then choose Docker or a native install.

~~~bash
git clone --branch codex/trueintent-measurement-reliability https://github.com/suncityldp/TrueIntent.git
cd TrueIntent
~~~

**Docker Compose**

~~~bash
docker compose up --build
~~~

<details>
<summary>Windows · PowerShell</summary>

Install Python 3.12 and Node.js 22.12+ and run these commands from the repository root.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
powershell -ExecutionPolicy Bypass -File .\scripts\start-trueintent.ps1
~~~

For phone uploads via QR code on a trusted network, append `-Lan` to the last command.

</details>

<details>
<summary>macOS / Linux</summary>

Install Python 3.12 and Node.js 22.12+ and run these commands from the repository root.

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHONPATH=backend python -m uvicorn trueintent.api:app --host 127.0.0.1 --port 8000
~~~

</details>

Open the [workspace](http://127.0.0.1:8000), [API docs](http://127.0.0.1:8000/docs) or [health check](http://127.0.0.1:8000/api/health). The default setup listens on the local machine only and stores experiment records in `data/trueintent.sqlite3`.

**Optional model connection.** In 模型设置, enter an OpenAI-compatible base URL, model name and API key if required. For LM Studio on the host, use `http://127.0.0.1:1234/v1` for a native install or `http://host.docker.internal:1234/v1` from Docker if the host service accepts container connections. For image tests, enable vision and select a model that accepts multiple images.

**Where the data goes.** When you use an external model, the text and images you submit go to the configured service. For the first 30 seconds of a video, the browser samples frames locally and sends only the selected frames, thumbnails and relevant text for evaluation. For isolated campaign work, use the [offline study commands](docs/campaign.md).

## Browser and agent integrations

- **Chrome / Edge.** Enable developer mode on the extensions page and load [extensions/chrome-sidebar](extensions/chrome-sidebar) as an unpacked extension. Use 内容运营 to capture a title and selected script, check claims and send the draft to the local workspace for visual review. Use 页面实验 for product pages and 方案复核 for shortlists and appliance studies. [Sidebar guide](extensions/chrome-sidebar/README.md)
- **MCP.** Install the backend dependencies. Configure the client to run `python -I -X utf8 scripts/start_mcp.py` from the repository root. The [project plugin, Skill, MCP and Chrome sidebar](docs/xhs-sync.md) support the Xiaohongshu note workflow. Version 0.9.2 provides 38 tools for commerce, delayed feedback, campaign settlement and creator analytics. The agent can judge blind commerce comparisons. Point both clients at the same `TRUEINTENT_DB` to share experiment records. [Example configuration](.agents/plugins/trueintent/mcp_config.json) · [Tool reference](.agents/skills/trueintent/references/workspace.md) · [Agent guide](.agents/skills/trueintent/SKILL.md)

## License and contributions

The source is available under [PolyForm Noncommercial 1.0.0](LICENSE). Commercial use requires prior written authorization. Contact [suncityldp@icloud.com](mailto:suncityldp@icloud.com). [Notice](NOTICE) · [Contributing and data handling](CONTRIBUTING.md)

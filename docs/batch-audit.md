# 批量上架核查

一批页面上架前，先确认同款同条件的实际支付金额，再核对公开承诺和候选稿。整个过程走本机规则，不调用模型，不操作商家账号，不自动修改商品。

## 从首页开始

1. 按[本机安装说明](v092-migration.md)准备 Python 和前端，启动工作台。已安装旧版的机器需要重新构建前端、重启后端并重新加载[侧栏目录](../extensions/chrome-sidebar/)。新版候选稿只有重新核对后才能使用。
2. 打开「批量上架核查」。点击「试跑 24 条合成样例」，用 D01 查看低报 500 元的原始页面与修订稿，用 D22 查看同范围付款依据冲突。示例标记保留到每条记录和导出文件。
3. 导入实际材料前先脱敏。可多选 v2 侧栏或核价单 JSON，或按[两表说明](audit-tables.md)选择页面表与独立凭证表。金额口径、SKU、活动、地区、渠道、数量、会员与其他资格不同的情景要分开。只有公开材料时可以先初筛。
4. 优先处理来源冲突和确证低报。同价时也要看必要条件及服务承诺。按 SKU、平台、原文或问题关键词搜索。每条保留输入序号，完全相同的分析按首条标记重复，仍单独展示。
5. 右侧查看核价依据和原稿问题。系统按已核实事实生成或检查建议，再把建议作为新页面复算。可改写建议，点击「按原凭证复检」。复检失败时修改单不输出这份建议。若原稿错误，修订稿通过也不会抹掉原件结论。复制到实际商品前须人工检查，改完实际页面后重新采集。
6. 「导出全批修改单」始终包含全部行，适合分派任务。「导出完整存档」保存规范化请求、依据、警告、已复检编辑和结果。单选存档重新导入时，服务端重新计算结论，忽略原报告里的判定。开始新批次前先导出，未复检的编辑不会保存。

## 如何解读

| 结果 | 后续动作 |
|---|---|
| 优先拦截 | 先解决同源、有效凭证间冲突、实付低报、资格不符或候选稿违背依据。候选建议与原件分开呈现 |
| 待补证 | 检查未核实或被排除的凭证、尚未确定的资格、同款多价格、仅有规则试算或费用披露问题 |
| 输入异常 | 按列和输入序号检查格式、范围及时间。未能匹配页面的凭证会额外列出。不可恢复的 CSV 结构错误需要重导整张表 |
| 核对一致 | 当前检查未发现差异。仍需人工确认凭证独立性、文案完整性和实际页面效果 |

独立核价数只回答金额是否有可用凭证。正价差表示要多付，负价差表示宣传价更高。无法得出唯一值时显示横线。核价单的规则试算即使与宣传价一致，也不能替代独立核实。一个订单有多个合理情景时，展开全部明细核对，不把最低情景当成确定价格。

## 调用接口

本机 `POST /api/compliance/batch` 接受 JSON。文件输入的每个 `text` 是 UTF-8 文件的文本内容。单件接受 `scan_version=2` 或 `quote_version=2`，兼容侧栏导出的 `{request,analysis}` 与工作台导出的 `{input,report}`。已保存的分析结果没有核价效力。文件之间不自动借价。批内来源冲突、同范围相反资格或遗漏其他凭证中的必要条件会被隔离。

```python
from pathlib import Path
import json
from urllib.request import Request, urlopen

def check(**payload):
    data = json.dumps({"batch_version": 1, **payload}, ensure_ascii=False).encode()
    req = Request("http://127.0.0.1:8000/api/compliance/batch", data=data,
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=60) as res:
        return json.load(res)

folder = Path("examples/audit")
report = check(pages_csv=(folder / "pages.csv").read_text(encoding="utf-8-sig"),
               proofs_csv=(folder / "proofs.csv").read_text(encoding="utf-8-sig"))
print(report["summary"])
updated = check(batch_id=report["batch_id"], source=report["source"],
                edits={"1": "到手价2999元，终身免费退换"})
print(updated["rows"][0]["retest"])  # 没有终身免费退换的依据，拦截
```

- 三种输入互斥。双表使用 `pages_csv` 和可选 `proofs_csv`；多文件使用 `files=[{"name": "A.json", "text": "..."}]`；存档复算使用 `batch_id`、`source` 与可选 `edits`。行号从 1 开始，传原序号的字符串。复检时提供想保留的全部编辑。
- `batch_id` 标识规范化输入，不包含后续编辑。复检建议有独立 `analysis_id`。摘要校验能发现意外改动，不是签名，无法证明凭证真实、身份或采集时间真实。不要让未授权人员修改存档。实际依据变更后，重新导入原始文件。
- `rows` 按输入顺序返回。各行包含原分析 `result`、处理状态 `status`、`codes`、`warnings`、`error`、复检结论 `retest` 和通过复检的 `repair`。来源冲突时保留输入，停止产生可用核价。单条扫描的 `revision_check` 独立于原件的 `findings`，仅 `ready` 允许返回非空 `usable_copy`。修订条件采用保守的事实匹配，自由改写可能需要人工核实。
- 每张 CSV 最多 200 条、4 MiB，每批最多 200 个单件 JSON，每件最多 4 MiB。合计请求上限 16 MiB，明细过大时分批处理。单件规则输出超过 2 MiB 时该条转输入异常，整批结果超过 32 MiB 时拒绝。HTTP 413 表示请求过大，422 表示结构错误或摘要不一致。HTTP 200 仍需检查每行状态。
- 系统不会在数据库持久化本批次。导出含原材料、宣传原文和取证关联，由持有人控制访问和保留期限。CSV 文本列防止表格执行公式，数值列以分导出。批量审核不确认未提供的事实，不代替现场验收或平台合规审批。

## 复跑

在已准备好的隔离环境中，从项目根目录执行下列命令。请使用新的输出路径。测试只会启动本地临时工作台和隔离浏览器。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
$env:TRUEINTENT_DB = Join-Path $PWD '.tmp/audit-test/workbench.sqlite'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.tmp/pw092b'
$run = '.tmp/audit-' + [guid]::NewGuid().ToString('N')
python -m pytest backend/tests/test_batch_audit.py backend/tests/test_revision_guard.py backend/tests/test_audit_tables.py --basetemp="$run/pytest"
node scripts/sidebar_revision_test.cjs
python scripts/audit_capacity.py "$run/capacity.json"
node scripts/benchmark_audit.cjs "$run/browser"
```

性能脚本先预热，交替运行 5 轮单件与批量。计时从选择文件到浏览器导出数据被读取并解析。系统文件保存、人工取证、审阅和实际上架不计时。单独的流程测试核对真实下载、重导、人工新增承诺、CSV 公式保护和窄屏布局。可以在命令最后追加 `flow` 只验证操作，或追加 `single` 只测单件。结果见[项目复盘](../reports/audit/review.md)。

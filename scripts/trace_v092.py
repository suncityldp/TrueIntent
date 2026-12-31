"""Reconcile *executed* test receipts, not collected test counts, against the stable ids."""

import csv
import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CRITERIA = ROOT / "examples/v092/criteria.json"
PY = "backend/trueintent/"
IMPLEMENTATIONS = [
    "extensions/chrome-sidebar/capture-v092.js",
    "extensions/chrome-sidebar/capture-v092.js",
    PY + "scan_v2.py",
    PY + "quote_v2.py",
    PY + "quote_v2.py",
    PY + "ocr_local.py",
    PY + "journey_v3.py",
    PY + "journey_export.py",
    PY + "campaign_v2.py",
    PY + "campaign_events.py",
    PY + "api.py",
]
LIMITS = {
    "A10": "MV3 实例中模拟 worker 代次改变，未强制结束浏览器宿主。",
    "B06": "授权结构夹具。真实登录遮罩与虚拟列表实现仍需实采核对。",
    "F04": "合成几何和坐标反映射，不代表真实 OCR 检出率。",
    "F08": "固定回答，时间为录屏偏移。未测真人注视。",
    "H10": "浏览器验证文件下载。训练、预测及到期核对通过工作台对应 HTTP 接口验证。",
    "K06": "加载真实扩展并直接打开其侧栏页面，未自动化系统工具栏。",
    "K08": "本机 Windows 和隔离 Linux 容器。托管 CI 尚未执行。",
    "E2E-4": "工作台导出与 API 训练、回流分段核对，未逐个点击训练和回流页面。",
    "E2E-6": "仅升级临时旧库，保留现用库。",
}


def nodes_from_xml(path):
    nodes = {}
    for el in ET.parse(path).iter("testcase"):
        key = el.get("classname").replace(".", "/") + ".py::" + el.get("name")
        if key.startswith("tests/"):
            key = "backend/" + key
        if "/" not in key.split("::")[0]:
            key = "backend/tests/" + key
        if key in nodes:
            raise ValueError("duplicate node " + key)
        nodes[key] = next(
            (
                tag
                for tag in ("failure", "error", "skipped")
                if el.find(tag) is not None
            ),
            "passed",
        )
    return nodes


def trace(out, nodes_file=None, legacy_file=None):
    def load(path):
        return json.loads(path.read_text(encoding="utf8"))

    nodes_file = nodes_file or out / "nodes.json"
    nodes = load(nodes_file)
    criteria = load(CRITERIA)
    expected = {
        f"{chr(65 + i)}{n:02}"
        for i, count in enumerate([10, 7, 8, 12, 7, 8, 10, 10, 6, 8, 8])
        for n in range(1, count + 1)
    } | {f"E2E-{i}" for i in range(1, 7)}
    if set(criteria) != expected:
        raise ValueError("invalid acceptance IDs")
    checks = load(out / "mv3.json")
    widths = {c["width"] for c in checks["checks"] if "width" in c}
    fixtures = {(c["site"], c["variant"]) for c in checks["checks"] if "site" in c}
    browser = (
        checks["passed"]
        and not checks["errors"]
        and {360, 390, 1440} <= widths
        and len(fixtures) == 8
        and load(out / "browser-result.json")["status"] == "passed"
    )
    ocr = load(out / "ocr-result.json")
    receipts = load(legacy_file or out / "legacy-rehearsal.json")["checks"]
    legacy = [r["version"] for r in receipts] == ["0.9.1", "0.9.2", "0.9.1"] and all(
        len({r[key] for r in receipts}) == 1 for key in ("binding", "snapshot", "model")
    )
    results = []
    for key, (base, expected_text) in criteria.items():
        e2e = key.startswith("E2E")
        group = [1, 5, 6, 8, 10, 11][int(key[-1]) - 1] if e2e else ord(key[0]) - 64
        code = key.replace("-", "_")
        matches = {n for n in nodes if "_v092" in n and code in n.split("::")[-1]}
        if key in ("C03", "C04"):
            matches.update(n for n in nodes if "test_C02_C05" in n and key in n)
        cases = sorted(matches)
        logs = [nodes_file.name] if matches else []
        success = all(nodes[n] == "passed" for n in matches)
        measured = [f"{len(matches)} 项 pytest 断言组"] if matches else []
        if key.startswith("B") or key in {
            "A01",
            "A03",
            "A04",
            "A06",
            "A07",
            "A10",
            "G10",
            "H10",
            "K02",
            "K06",
            "K07",
            "E2E-1",
            "E2E-2",
            "E2E-4",
            "E2E-5",
        }:
            cases.append("scripts/browser_v092.cjs")
            logs.append("mv3.json")
            success = success and browser
            if key in {"E2E-1", "E2E-2", "A10", "K02"}:
                success = success and any(
                    c.get("case") == key or key in c.get("cases", [])
                    for c in checks["checks"]
                )
            measured.append("MV3 / 8 份夹具 / 3 种宽度")
            if key in {"G10", "H10", "E2E-4"}:
                logs.append("journey-v3.json")
                success = success and load(out / "journey-v3.json")["verifiedDownload"]
            if key == "E2E-5":
                logs.append("campaign.json")
                success = success and load(out / "campaign.json")["release"] == [
                    "B",
                    "B",
                ]
        if key in {"F06", "F07", "F08", "K03", "K08", "E2E-3"}:
            cases.append("scripts/ocr_v092.py::run")
            logs.append("ocr-result.json")
            success = (
                success
                and ocr["status"] == "passed"
                and ocr["warm_n"] >= 30
                and ocr["failed"] == 0
            )
            measured.append("真实 OCR / 校对、撤销、自然与辅助请求")
        if key in {"K01", "K05", "E2E-6"}:
            cases.append("scripts/legacy_v092.py::run")
            logs.append("legacy-rehearsal.json")
            success = success and legacy
            measured.append("三阶段模型、快照、绑定摘要比对")
        if key == "K08":
            cases.append("scripts/verify_v092.py::docker")
            logs.append("docker-result.json")
            success = success and load(out / "docker-result.json")["status"] == "passed"
            measured.append("隔离容器")
        if key == "K05":
            implementation = PY + "migration_v092.py"
        else:
            implementation = IMPLEMENTATIONS[group - 1]
        if not cases or not all(
            (ROOT / p.split("::")[0]).exists() for p in [*cases, implementation]
        ):
            raise ValueError("orphan " + key)
        if not all((out / f).is_file() for f in logs):
            raise ValueError("missing receipt " + key)
        results.append(
            {
                "case_id": key,
                "p0_id": f"P0-{group:02}",
                "baseline": base,
                "expected": expected_text,
                "test_node": " | ".join(cases),
                "implementation": implementation,
                "command": "python scripts/verify_v092.py --suite all-offline --out reports/v092",
                "actual": " + ".join(measured),
                "status": "passed" if success else "failed",
                "evidence": " | ".join(f"{out.name}/{l}" for l in logs),
                "limitation": LIMITS.get(key, "合成或本地回归，现场另验。"),
            }
        )
    with (out / "traceability.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=results[0])
        writer.writeheader()
        writer.writerows(results)
    return dict(Counter(r["status"] for r in results))

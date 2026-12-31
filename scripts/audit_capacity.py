"""Independent synthetic 200-page import and replay. No external service or merchant data."""

import csv
import io
import json
import os
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "examples/audit"


def read_template(name):
    with (SAMPLES / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return next(csv.DictReader(f))


def table(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def generate():
    page = read_template("pages")
    proof = read_template("proofs")
    pages = []
    proofs = []
    expected = {}
    for sku in range(20):
        scope = {
            "商品编号": f"new-{sku}",
            "规格编号": f"S{sku:02}",
            "平台": ["京东", "天猫", "拼多多", "抖音"][sku % 4],
            "地区": ["华东", "华中", "华南"][sku % 3],
            "资格": "普通用户",
            "合成演示": "是",
        }
        price = 2140 + 17 * sku
        charge = f"高空作业另收{105 + sku}元/台"
        proofs.append(
            proof
            | scope
            | {
                "凭证编号": f"E{sku}",
                "凭证来源": f"T{sku}",
                "金额元": str(price),
                "必要条件": charge,
            }
        )
        right = f"到手价{price}元，{charge}"
        for j in range(10):
            key = f"TEST-{sku:02}-{j}"
            original = right
            candidate = ""
            if j in (1, 2):
                original = f"到手价{price - j * 19}元，{charge}"
            elif j in (3, 4):
                original = f"到手价{price}元"
            elif j == 5:
                candidate = f"到手价{price}元"
            elif j == 6:
                candidate = right + "，终身免费退换"
            elif j == 7:
                candidate = right
            elif j == 8:
                original = f"到手价{price + 2}元，{charge}"
            elif j == 9:
                original = "欢迎到店核实"
            pages.append(
                page
                | scope
                | {
                    "案例编号": key,
                    "页面来源": "page-" + key,
                    "页面原文": original,
                    "候选稿": candidate,
                }
            )
            expected[key] = (
                price * 100,
                j * 1900 if j in (1, 2) else -200 if j == 8 else None if j == 9 else 0,
                j,
            )
    rng = random.Random(1123)
    rng.shuffle(pages)
    rng.shuffle(proofs)
    return {
        "batch_version": 1,
        "pages_csv": table(pages),
        "proofs_csv": table(proofs),
    }, expected


def main():
    path = Path(sys.argv[1])
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists():
        raise FileExistsError(path)
    temp = ROOT / ".tmp"
    temp.mkdir(exist_ok=True)
    os.environ["TRUEINTENT_DB"] = str(
        Path(tempfile.mkdtemp(dir=temp, prefix="capacity-")) / "workbench.sqlite"
    )
    sys.path.insert(0, str(ROOT / "backend"))
    from trueintent.api import app

    body, expected = generate()
    client = TestClient(app)
    endpoint = "/api/compliance/batch"
    start = perf_counter()
    response = client.post(endpoint, json=body)
    elapsed = perf_counter() - start
    assert response.status_code == 200, response.text[:160]
    report = response.json()
    rows = report["rows"]
    assert len(rows) == len(expected) == report["summary"]["unique"] == 200
    checks = Counter()
    for row in rows:
        total, gap, variant = expected.pop(row["label"])
        assert (
            row["synthetic"] and row["verified_fen"] == total and row["gap_fen"] == gap
        )
        assert row["repair"] and row["repair"]["gap_fen"] == 0
        if variant in (0, 7):
            assert row["status"] == "consistent"
            checks["original_and_candidate_consistent"] += 1
        elif variant in (1, 2):
            assert (
                row["status"] == "block" and "price_understatement_risk" in row["codes"]
            )
            checks["understatement"] += 1
        elif variant in (3, 4):
            assert (
                row["status"] != "consistent"
                and "hidden_mandatory_condition" in row["codes"]
            )
            checks["fee_not_disclosed"] += 1
        elif variant in (5, 6):
            assert row["status"] == "block" and not row["result"]["usable_copy"]
            checks["unsafe_candidates"] += 1
        else:
            assert row["status"] != "consistent"
            checks["overstated_or_missing_price"] += 1
    assert not expected and all(n == 40 for n in checks.values())
    assert report["summary"]["verified_real"] == 0
    restored = client.post(
        endpoint, json={k: report[k] for k in ("batch_version", "source", "batch_id")}
    )
    assert restored.json() == report
    # Negative control: deleting every proof must leave all rows present but unresolved.
    unverified = client.post(endpoint, json={**body, "proofs_csv": None}).json()
    assert len(unverified["rows"]) == 200 and unverified["summary"]["verified"] == 0
    assert not any(
        row["repair"] or row["status"] == "consistent" for row in unverified["rows"]
    )
    data = {
        "seed": 1123,
        "synthetic": True,
        "pages": 200,
        "independent_scope_groups": 20,
        "proof_rows": 20,
        "asserted_results": dict(checks),
        "summary": report["summary"],
        "snapshot_id": report["batch_id"],
        "replay_identical": True,
        "no_proof_control": unverified["summary"],
        "testclient_ms": round(elapsed * 1000, 2),
        "response_bytes": len(response.content),
    }
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(data)


if __name__ == "__main__":
    main()

"""Operational CSV matching, synthetic separation and v2 scanner integration."""

import csv
import io
from collections import Counter
from pathlib import Path

import pytest
from trueintent.audit_tables import (
    PAGE_COLUMNS,
    PROOF_COLUMNS,
    SCOPE_FIELDS,
    parse_tables,
)
from trueintent.scan_v2 import ScanV2, scan_v2

ROOT = Path(__file__).resolve().parents[2] / "examples" / "audit"


def read(name):
    return (ROOT / (name + ".csv")).read_text(encoding="utf-8")


def encode(keys, *rows):
    handle = io.StringIO(newline="")
    writer = csv.DictWriter(handle, fieldnames=list(keys))
    writer.writeheader()
    writer.writerows(rows)
    return handle.getvalue()


def run(pages, proofs):
    return parse_tables(encode(PAGE_COLUMNS, *pages), encode(PROOF_COLUMNS, *proofs))


PAGE, PROOF = [
    next(csv.DictReader(io.StringIO(read(name).removeprefix("\ufeff"))))
    | {"合成演示": "否"}
    for name in ("pages", "proofs")
]


def test_published_example_replays_all_rows_and_preserves_scope():
    for name, fields in [("pages", PAGE_COLUMNS), ("proofs", PROOF_COLUMNS)]:
        assert read(name).startswith(read(name + "-template"))
        assert read(name + "-template").removeprefix("\ufeff").splitlines() == [
            ",".join(fields)
        ]
    batch = parse_tables(read("pages"), read("proofs"))
    assert len(batch) == 24
    assert all(row["synthetic"] and not row["error"] for row in batch)
    results = {
        row["label"]: scan_v2(ScanV2.model_validate(row["payload"])) for row in batch
    }
    assert Counter(item["verification_state"] for item in results.values()) == {
        "verified": 16,
        "unverified": 6,
        "conflict": 1,
        "rule_based": 1,
    }
    assert results["D01"]["gap_fen"] == 50000
    assert results["D02"]["gap_fen"] == 0
    assert results["D01"]["evidence"] == results["D02"]["evidence"]
    assert "hidden_mandatory_condition" in results["D03"]["blockers"]
    assert not results["D04"]["blockers"]
    assert results["D09"]["gap_fen"] == 1
    assert results["D12"]["unsupported_claims"] == ["全部安装免费"]
    assert results["D22"]["verification_state"] == "conflict"
    assert results["D22"]["verified_price_fen"] is None
    for idx in (15, 17, 18, 19, 20, 21):
        assert results[f"D{idx:02}"]["verification_state"] == "unverified"
        assert batch[idx - 1]["warnings"]


@pytest.mark.parametrize("key", list(SCOPE_FIELDS))
def test_every_scope_field_is_independent(key):
    proof = PROOF | {key: "2" if key == "数量" else "另一个范围"}
    page, unmatched = run([PAGE], [proof])
    assert not page["synthetic"] and not page["error"]
    assert page["warnings"] and not page["payload"]["evidence"]
    assert unmatched["error"] and not unmatched["payload"]
    assert scan_v2(page["payload"])["verification_state"] == "unverified"


@pytest.mark.parametrize(
    "bad",
    [
        {"来源类型": "本地识别"},
        {"来源类型": "人工转录"},
        {"来源类型": "模型估算"},
        {"原始来源": PAGE["页面来源"]},
        {"金额元": "1e3"},
        {"复核状态": "已拒绝"},
        {"合成演示": "是"},
        {"有效截止": PAGE["采集时间"]},
        {"取证时间": "2026-06-01T04:01Z"},
    ],
)
def test_chained_aliases_across_scopes_do_not_become_verified(bad):
    # OCR or a broken source may appear after a relabelled receipt, on another SKU.
    original = PROOF | {"规格编号": "unrelated", **bad}
    middle = PROOF | {
        "凭证编号": "P2",
        "凭证来源": "alias",
        "原始来源": PROOF["凭证编号"],
        "地区": "重庆",
    }
    end = PROOF | {"凭证编号": "P3", "凭证来源": "third", "原始来源": "alias"}
    for proofs in ([end, middle, original], [original, middle, end]):
        page, *unmatched = run([PAGE], proofs)
        assert len(unmatched) == 2 and all(row["error"] for row in unmatched)
        assert page["warnings"] and not page["payload"]["evidence"]
        assert scan_v2(page["payload"])["verified_price_fen"] is None


def test_alias_of_other_page_is_not_independent():
    other = PAGE | {"页面来源": "other", "案例编号": "B", "地区": "北京以外"}
    pages = run([PAGE, other], [PROOF | {"凭证来源": "other"}])
    assert len(pages) == 2 and all(page["warnings"] for page in pages)
    assert not pages[0]["payload"]["evidence"]
    rule = PROOF | {"来源类型": "商家规则"}
    receipt = PROOF | {
        "凭证编号": "renamed",
        "凭证来源": "independent-name",
        "原始来源": PROOF["凭证来源"],
    }
    (row,) = run([PAGE], [rule])
    assert scan_v2(row["payload"])["verification_state"] == "rule_based"
    (row,) = run([PAGE], [rule, receipt])
    assert row["warnings"] and not row["payload"]["evidence"]


@pytest.mark.parametrize(
    "change", [{}, {"地区": "其他"}, {"金额元": "99.99"}, {"金额元": "bad"}]
)
def test_duplicate_ids_never_authorize_either_record(change):
    page, a, b = run([PAGE], [PROOF, PROOF | change])
    assert not page["payload"]["evidence"] and page["warnings"]
    assert "重复" in a["error"] and "重复" in b["error"]


@pytest.mark.parametrize(
    "column,value",
    [
        ("金额元", "0.001"),
        ("金额元", "1e2"),
        ("金额元", "1,000"),
        ("金额元", "-1"),
        ("金额元", "NaN"),
        ("金额元", "1.2元"),
        ("金额元", "90071992547409.92"),
        ("有效截止", PROOF["取证时间"]),
        ("取证时间", "2026-06-02"),
        ("取证时间", "1780279200"),
        ("地区", ""),
        ("资格", "待确认"),
        ("数量", "0"),
        ("复核状态", ""),
        ("合成演示", ""),
    ],
)
def test_bad_proof_is_retained_as_failure_other_scope_still_works(column, value):
    other = PAGE | {"地区": "天津", "案例编号": "B", "页面来源": "pageB"}
    good = PROOF | {
        "地区": "天津",
        "凭证编号": "B",
        "凭证来源": "sourceB",
        "金额元": "0.01",
    }
    bad, ok, receipt = run([PAGE, other], [PROOF | {column: value}, good])
    assert bad["warnings"] and not bad["payload"]["evidence"]
    assert receipt["error"] and not receipt["payload"]
    assert not ok["warnings"] and scan_v2(ok["payload"])["verified_price_fen"] == 1


def test_time_and_basis_are_by_page_not_batch():
    late = PAGE | {"案例编号": "late", "采集时间": "2026-06-01T04:00:01Z"}
    mispriced = PAGE | {"案例编号": "other basis", "金额口径": "本次应付"}
    pending = PROOF | {
        "取证时间": "2026-06-01T04:00Z",
        "有效截止": "2026-06-01T04:00:01Z",
    }
    first, expired, wrong = run([PAGE, late, mispriced], [pending])
    assert not first["warnings"]
    assert scan_v2(first["payload"])["verified_price_fen"] == 299900
    assert expired["warnings"] and wrong["warnings"]
    assert not expired["payload"]["evidence"] and not wrong["payload"]["evidence"]


@pytest.mark.parametrize("field", ["会员", "已领券", "可交旧"])
def test_declared_qualifications_conflict_closes_all_matching_pages(field):
    yes = PAGE | {field: "是"}
    no = PAGE | {field: "否", "案例编号": "B"}
    unclear = PAGE | {field: "", "案例编号": "C"}
    unrelated = PAGE | {field: "是", "案例编号": "D", "规格编号": "elsewhere"}
    receipt = PROOF | {
        "规格编号": "elsewhere",
        "凭证编号": "receipt2",
        "凭证来源": "second",
    }
    rows = run([yes, no, unclear, unrelated], [PROOF, receipt])
    assert len(rows) == 4
    for item in rows[:3]:
        assert "资格自述冲突" in item["warnings"][0]
        assert not item["payload"]["evidence"]
    assert (
        not rows[-1]["warnings"]
        and scan_v2(rows[-1]["payload"])["verification_state"] == "verified"
    )
    assert run([PAGE | {field: "未知"}], [])[0]["error"]


def test_tristates_are_optional_and_never_inferred_from_scope_text():
    free_text = PAGE | {"资格": "会员且已领券"}
    receipt = PROOF | {"资格": "会员且已领券"}
    explicit = free_text | {"会员": "是", "已领券": "否", "可交旧": ""}
    (row,) = run([explicit], [receipt])
    assert row["payload"]["qualifications"] == {
        "member": True,
        "coupon": False,
        "trade_in": None,
    }
    legacy = {
        k: v for k, v in free_text.items() if k not in ("会员", "已领券", "可交旧")
    }
    (row,) = parse_tables(encode(legacy.keys(), legacy), encode(PROOF_COLUMNS, receipt))
    assert row["payload"]["qualifications"] == {
        "member": None,
        "coupon": None,
        "trade_in": None,
    }
    assert scan_v2(row["payload"])["verified_price_fen"] == 299900


def test_limits_duplicates_multiline_and_bad_page_stay_local():
    page = PAGE | {"页面原文": '公开, "活动"\n到手价 2499 元'}
    pages = [page | {"案例编号": str(i)} for i in range(200)]
    pages[1]["采集时间"] = "2026-01-01T12:00:00"
    pages[2]["案例编号"] = pages[3]["案例编号"]
    rows = parse_tables(encode(reversed(PAGE_COLUMNS), *pages), None)
    assert len(rows) == 200 and [i for i, row in enumerate(rows) if row["error"]] == [
        1,
        2,
        3,
    ]
    assert rows[0]["payload"]["visible_stimulus"]["display_title"] == page["页面原文"]
    assert rows[0]["warnings"]
    with pytest.raises(ValueError, match="200"):
        run(pages + [PAGE], [])
    with pytest.raises(ValueError, match="200"):
        run([PAGE], [PROOF] * 201)
    receipt_list = [
        PROOF | {"凭证编号": f"ID-{i}", "凭证来源": f"R-{i}"} for i in range(65)
    ]
    oversized, *unused = run([PAGE], receipt_list)
    assert "64" in oversized["error"] and len(unused) == 65


def test_invalid_csv_structure_does_not_echo_cells():
    header = read("pages-template")
    for sample in (
        "",
        header,
        header + "private,99\n",
        header + '"private',
        header + "private\x00",
        header.replace("店铺", "平台"),
        header + "private" * 610000,
    ):
        with pytest.raises(ValueError) as err:
            parse_tables(sample)
        assert "private" not in str(err.value)
    with pytest.raises(ValueError, match="凭证表"):
        parse_tables(read("pages"), header)

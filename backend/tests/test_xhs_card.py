"""Blind-reader and single-note diagnostics should agree on what the offer means."""

import pytest
from trueintent.xhs import GoalNote, analyze, inspect_claims


@pytest.mark.parametrize(
    ("title", "body", "missing"),
    [
        ("两人一起去", "体验每人168元，两个人一起336元。", []),
        ("2人同行", "2个人报名会一起安排座位。", []),
        ("两人同行", "两部手机和2个外壳。", ["2人"]),
        ("两个人一起", "只有两个人偶摆在店里。", ["2人"]),
    ],
)
def test_people_not_products(title, body, missing):
    assert inspect_claims(title, "", body)["unmatched"] == missing


def test_package_price_never_disappears_when_receipt_is_on_second_photo():
    report = analyze(
        GoalNote(
            title="陶艺双人共168元",
            body="周末一起做碗，成品另约时间自取。",
            pages=["陶艺每人168元，双人合计336元。"],
            brief={"objective": "consult"},
        )
    )
    assert report["decision"]["state"] == "verify"
    assert report["decision"]["location"] == "图 2"
    assert report["drafts"]["lead"] == "陶艺每人168元，双人合计336元"
    assert report["claims"][0]["status"] == "page"
    assert "168" not in report["opening"]


def test_no_commercial_cta_from_technical_words():
    r = analyze(
        GoalNote(
            title="教学笔记",
            body="先检查元数据，再按下确认键保存。",
            brief={"objective": "consult"},
        )
    )
    assert r["decision"]["state"] == "need_evidence"
    assert not r["drafts"]["closing"]


def test_consultation_with_no_dates_does_not_offer_stock():
    r = analyze(
        GoalNote(
            title="体验费用",
            body="体验费每人99元。练习材料可带走，工具留在现场。",
            brief={"objective": "consult"},
        )
    )
    assert "99元" in r["drafts"]["lead"]
    assert "还有" not in r["drafts"]["closing"] or "哪项费用" in r["drafts"]["closing"]

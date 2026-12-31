"""Regression checks for publishability and useful abstention across business goals."""

from trueintent.xhs import GoalNote, analyze, inspect_claims


def review(title, body, goal="book", cover="", pages=(), keywords=()):
    return analyze(
        GoalNote(
            title=title,
            body=body,
            cover_text=cover,
            keywords=keywords,
            pages=pages,
            brief={"version": 2, "objective": goal},
        )
    )


def test_time_attached_to_action():
    d = review(
        "周三晚上八点开课",
        "周三 20:00 签到，20:30 开课。工作室主页可报名。",
        cover="20:00 开课",
    )
    assert d["decision"]["state"] == "verify"
    assert "20:30" in d["decision"]["first"] and "20:00" in d["decision"]["first"]
    assert not inspect_claims("周三晚上八点开课", "20:00 开课", "周三20:00 开课")[
        "unmatched"
    ]


def test_eligibility_cannot_be_dropped():
    for goal in ["save", "book", "general"]:
        d = review(
            "零基础也能上课",
            "周六10:00上课。报名仅限能独立配色的学员，不接收零基础学员。点主页预约。",
            goal,
        )
        assert d["decision"]["state"] == "verify" and "零基础" in d["decision"]["first"]
    assert (
        review("不接收零基础报名", "周六上午上课，不接收零基础报名。点主页预约。")[
            "decision"
        ]["state"]
        != "verify"
    )


def test_missing_quote_on_page_is_not_support():
    d = review(
        "全价九十九元", "活动地点在海边。", "buy", "售价99元", ["此款售价79元。"]
    )
    assert all(c["status"] == "missing" for c in d["claims"])


def test_pack_units():
    assert not inspect_claims("10包装", "", "一盒共十包装，每包24克。")["unmatched"]
    assert inspect_claims("12色", "", "共8色，含12个空槽。")["unmatched"] == ["12色"]


def test_booking_and_purchase_require_specific_evidence():
    for d, clues in [
        (
            review("现场诗歌分享", "地点为区图书馆。门票每人25元，今天开始预订。"),
            ["日期", "时间", "入口"],
        ),
        (review("新款信纸上架", "每份直接拍，纸张不能定制。", "buy"), ["数量", "价格"]),
    ]:
        assert d["decision"]["state"] == "need_evidence"
        assert all(s in d["decision"]["first"] for s in clues)
        assert not d["drafts"]["titles"]


def test_service_inquiry_needs_no_fixed_price():
    d = review(
        "今天这单",
        "最近挺忙。我们在南京做老家具维修，能接掉漆和磕碰。先看破损范围，再给报价。有需要可以找我。",
        "consult",
        keywords=["家具维修"],
    )
    assert d["decision"]["state"] == "edit" and "南京" in d["drafts"]["lead"]
    assert "报价" in d["drafts"]["cover"] and "预算" not in d["drafts"]["closing"]


def test_preserve_working_template():
    d = review(
        "出游分工，谁负责什么？",
        "把任务表转给同伴，填上名字。负责导航的人（ ）准备路线。负责后勤的人（ ）准备饮水。",
        "share",
    )
    assert d["decision"]["state"] == "keep" and not d["drafts"]["titles"]


def test_promote_real_answer():
    d = review(
        "最近的日子",
        "最近很忙。以前浇花，水一直滴到地面。我把闲置的烤盘放在花盆下面，滴下来的水都接住了。",
        "open",
        keywords=["浇花"],
    )
    assert "烤盘" in d["drafts"]["lead"]
    assert "滴" in d["drafts"]["titles"][0] and "烤盘" in d["drafts"]["cover"]

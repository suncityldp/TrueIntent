"""An event proposal is not a booking opportunity."""

from trueintent.xhs import GoalNote, analyze


def test_unconfirmed_venue_precedes_cta():
    r = analyze(
        GoalNote(
            title="周日来广场听乐队吧",
            cover_text="欢迎大家来",
            body="我们准备在社区广场办一场演出。场地还没批下来，暂时不能预订。审批后再公布场次。",
            brief={"version": 2, "objective": "book"},
        )
    )
    d = r["decision"]
    assert d["state"] == "need_evidence"
    assert "场地" in d["first"] and "邀请" in d["first"] and "还没批" in d["source"]
    assert not r["drafts"]["closing"]


def test_booking_needs_actual_slot():
    r = analyze(
        GoalNote(
            title="零基础来试试",
            cover_text="周末工坊",
            body="以前每周都在工作室练习，下午的阳光很好。现在可以和朋友来做手工，私信我问名额。",
            brief={"version": 2, "objective": "book"},
        )
    )
    assert "时段" in r["decision"]["first"] and "日期" in r["decision"]["first"]


def test_interval_is_not_publication_schedule():
    r = analyze(
        GoalNote(
            title="今天有点意思",
            cover_text="阳台的一天",
            body="从春天起每周一都在固定位置拍一张照片，记录盆栽长势。看叶片的变化，特别直观。",
            keywords=["盆栽"],
            brief={"version": 2, "objective": "follow"},
        )
    )
    assert "记录" in r["drafts"]["closing"] and "每周" not in r["drafts"]["closing"]
    assert "记录" in r["drafts"]["titles"][0]

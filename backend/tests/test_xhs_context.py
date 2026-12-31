"""Quantity context on a visible card differs from the number of things promised."""

import pytest
from trueintent.xhs import GoalNote, analyze, inspect_claims


@pytest.mark.parametrize(
    ("claim", "body", "missing"),
    [
        ("日常 VOL.23", "这个月织了一个小包。", False),
        ("第七种造型", "今天聊聊这条腰带。", False),
        ("7种造型", "今天聊聊这条腰带。", True),
        ("第七天到货", "第三天就到了。", True),
        ("体验2周", "用了两个星期。", False),
        ("下午 4 点集合", "16:00 集合。", False),
        ("5 个小杯", "装满三杯。", True),
        ("5 个小杯", "装满五杯。", False),
    ],
)
def test_context(claim, body, missing):
    assert bool(inspect_claims(claim, "", body)["unmatched"]) == missing


def report(t, b, g, p=()):
    return analyze(
        GoalNote(title=t, body=b, pages=p, brief={"version": 2, "objective": g})
    )


def test_numbered_checks_not_unrelated_pages():
    title = "交稿前检查这 3 处"
    body = "保留这张检查单，交付时逐项打勾。先用原文件检查。"
    pages = ["一看图片。查看边缘。", "二看文字。核对拼写。", "三看署名。确认作者。"]
    d = report(title, body, "save", pages)
    assert d["decision"]["state"] == "keep"
    assert not d["unmatched"]
    assert report(title, body, "save", [pages[0], pages[2]])["unmatched"]


def test_booking_footage_is_not_a_time_slot():
    d = report("带朋友一起来画画", "周末想约可以私信。图里是下午的光线。", "book")
    assert (
        d["decision"]["state"] == "need_evidence" and "时间" in d["decision"]["first"]
    )


def test_bookable():
    d = report(
        "朋友约拍",
        "来拍照吧。周六 15 点空一组，双人共 320 元，含 10 张底片。主页预约，确认后留档期。",
        "book",
    )
    assert d["decision"]["state"] == "keep"


def test_forwardable_plan():
    d = report(
        "遛娃和逛书店",
        "周末分开行动，适合转给同伴。去书店或去游乐场，自由选择。",
        "share",
        ["发给朋友选。上午十点在书店分头行动，下午一点大门集合。"],
    )
    assert d["decision"]["state"] == "keep"

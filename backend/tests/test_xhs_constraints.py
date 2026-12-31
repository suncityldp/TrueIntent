"""Disallow suggestions or reader decisions that obscure a known prerequisite."""

import pytest
from trueintent.xhs import GoalNote, analyze, inspect_claims


def review(title, body, goal="save", pages=(), cover=""):
    return analyze(
        GoalNote(
            title=title,
            body=body,
            cover_text=cover,
            pages=pages,
            brief={"version": 2, "objective": goal},
        )
    )


@pytest.mark.parametrize(
    ("promise", "facts", "must"),
    [
        ("全天随到随办", "上午可以排队。下午只接预约的人。", "下午"),
        ("无需核对字段顺序", "先把每个字段拖到完全一样的顺序。再复制进去。", "顺序"),
        ("一人也保证出发", "每场满八人才走。人数不足会退款。", "八人"),
    ],
)
def test_card_requires_qualification(promise, facts, must):
    d = review("这次活动", facts, "general", cover=promise)
    assert d["decision"]["state"] == "verify" and must in d["decision"]["first"]
    assert not d["drafts"]["titles"]


def test_single_registration_does_not_guarantee_departure():
    d = review("一个人也能报名", "每场满八人才走。人数不足会退款。", "general")
    assert not any(f["code"].startswith("scope") for f in d["findings"])


def test_duration_and_nested_clock():
    assert not inspect_claims(
        "周五10:00 开始", "", "周五上午上课。十点到十一点半，准备材料。"
    )["unmatched"]
    assert inspect_claims("周五10:00 开始", "", "周五下午上课。两点到五点。")[
        "unmatched"
    ]


def test_series_is_not_a_quantity():
    assert not inspect_claims("周末手记 08", "", "正文里的操作。")["unmatched"]
    assert inspect_claims("便宜 08 元", "", "售价不同。")["unmatched"]


def test_unresolved_version_wins_over_generic_tips():
    d = review(
        "我的图稿用法",
        "先把纸铺平。沿着虚线折出一个角。原稿有两版，看不出是哪一版。还在找原版，先别裁纸。",
    )
    assert d["decision"]["state"] == "need_evidence" and "版" in d["decision"]["first"]
    assert not d["drafts"]["titles"]


def test_when_only_inner_page_carries_offer():
    d = review(
        "自己选出来的照片",
        "今天收到照片，朋友选得很快。我们沿湖边走，她说喜欢看这次的风景。",
        "consult",
        ["公园的小路", "南京，周末，室外拍摄一小时，299元含精修三张。请私信日期。"],
    )
    assert d["decision"]["location"] == "图 3" and "299" in d["drafts"]["lead"]


def test_keep_concrete_instructions():
    d = review(
        "衬衫袖口改短",
        "先把衣服熨平，量好标线。我这件要收 2 厘米。脱下来后把袖口往里收 1 厘米。再固定，沿边缝好。注意只适合直袖，宽口袖先别剪。",
        pages=["尺子放平，对准边缘。", "画线后固定。"],
        cover="袖口收 2 厘米",
    )
    assert d["decision"]["state"] == "keep"

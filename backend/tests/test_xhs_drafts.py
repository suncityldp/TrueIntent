"""A suggested repair should survive the same editorial checks as an input."""

import json
from pathlib import Path

import pytest
from trueintent.xhs import Note, analyze


@pytest.mark.parametrize(
    ("title", "body", "keywords", "phrase"),
    [
        (
            "陶艺双人共120元",
            "体验课每人120元，两个人一起是240元。周末需要预约。",
            ["陶艺", "体验课"],
            "两个人一起是240元",
        ),
        ("周末也只要39元", "工作日39元，周末49元。", ["花束"], "周末49元"),
        (
            "外地游客也能报名",
            "活动只收本地家庭，报名时带证件。外地游客可以参观，不能报名。",
            ["手作课"],
            "只收本地家庭",
        ),
    ],
)
def test_rewrite_uses_complete_terms(title, body, keywords, phrase):
    note = Note(title=title, body=body, keywords=keywords, goal="consult")
    draft = analyze(note)["drafts"]
    assert phrase in draft["lead"] and draft["lead"] in body
    assert phrase in draft["cover"] and draft["cover"] in body
    assert draft["titles"]


def test_section_heading_is_not_a_price_explanation():
    note = Note(
        title="人人到手399元",
        body="① 先检查外观。② 再看积分。③ 确认领券资格。仅限新会员领取折扣券后才是399元，普通价499元。",
    )
    draft = analyze(note)["drafts"]
    assert "普通价499元" in draft["lead"] and "仅限新会员" in draft["lead"]


def test_apply_suggestions_to_all_problem_cases():
    folder = Path(__file__).resolve().parents[2] / "examples/xhs"
    problems = []
    for file in ("acceptance.json", "fresh.json", "unseen.json"):
        for row in json.loads((folder / file).read_text(encoding="utf8")):
            original = Note.model_validate(row["bad"])
            d = analyze(original)["drafts"]
            assert d["titles"] and d["outline"], row["id"]
            if d["cover"]:
                assert d["cover"] not in d["titles"][0]
            for title in d["titles"]:
                new = original.model_copy(
                    update={"title": title, "cover_text": d["cover"]}
                )
                for f in analyze(new)["findings"]:
                    if f["severity"] == "risk" and f["area"] in {"title", "cover"}:
                        problems.append((row["id"], title, d["cover"], f["code"]))
    assert not problems, problems

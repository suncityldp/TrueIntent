"""Guard the shared goal vocabulary and critical business facts across all paths."""

from itertools import product
from typing import get_args

import pytest
from trueintent.xhs import GoalNote, analyze
from trueintent.xhs_editor import TASKS
from trueintent.xhs_goals import ENTRIES, GOALS, Entry, Goal
from trueintent.xhs_panel import Draft, _check_path


def test_catalog_agrees_with_schema_and_decisions():
    assert set(get_args(Goal)) == set(GOALS) == set(TASKS)
    assert set(get_args(Entry)) == set(ENTRIES)
    assert len({t.metric for t in TASKS.values()}) == len(GOALS)


@pytest.mark.parametrize(("goal", "entry"), list(product(GOALS, ENTRIES)))
def test_price_must_survive_goal_and_entry_switches(goal, entry):
    data = GoalNote(
        title="双人合计 180 元",
        body="体验课每人180元。两个人一共360元。到店领取工具。",
        cover_text="周末陶艺体验",
        brief={
            "version": 2,
            "objective": goal,
            "entry": entry,
            "query": "陶艺" if entry == "search" else "",
        },
    )
    result = analyze(data)
    d = result["decision"]
    assert d["label"] == GOALS[goal] and d["entry_label"] == ENTRIES[entry]
    assert d["state"] == "verify"
    assert d["metric"] == TASKS[goal].metric
    assert "每人" in d["first"] and "360" in d["first"] + d["source"]
    assert not result["drafts"]["closing"]


@pytest.mark.parametrize(
    ("card", "retelling"),
    [("全天随到随修", "下午要提前预约"), ("上午现场排队", "全天随到随修")],
)
def test_appointment_cannot_win_on_a_false_promise(card, retelling):
    body = "上午现场排队。下午只接提前预约的人。"
    draft = Draft(title=card, body=body)
    path = {"steps": [{"verified": True}], "status": "finished", "retelling": retelling}
    assert _check_path(draft, path, [body])


def test_use_author_options_for_discussion():
    result = analyze(
        GoalNote(
            title="这次书友会的尝试",
            body="我们试了两个办法。一种是各自选书，另一种是现场抽签。现场各有支持的人。",
            brief={"version": 2, "objective": "comment"},
        )
    )
    assert all(i in result["drafts"]["closing"] for i in ("各自选书", "现场抽签"))

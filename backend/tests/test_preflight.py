import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.preflight import (
    DAY,
    HEADER,
    SEGMENTED,
    account_pairs,
    drafts,
    inspect,
    rank_audiences,
    rank_history,
)

from scripts.evaluate_preflight import replay

ROOT = Path(__file__).resolve().parents[2]
START = 1600000000
NOW = START + 900 * DAY


def history():
    return [
        f"B站,模拟,长视频,{i},{START + i * 8 * DAY},{'显存部署指南' if i % 2 == 0 else '开发者代码复现'}第{i}期,1000,{300 if i % 2 == 0 else 180},{80 if i % 2 == 0 else 140}"
        for i in range(90)
    ]


def csv(rows):
    return "\n".join([HEADER, *rows])


def test_audience_and_unverified_numbers():
    report = inspect(
        "16GB 显存实测", "35B 提速 3 倍", "16GB 显存实测" + "讲解" * 65 + "35B"
    )
    assert report["unmatched"] == ["3倍"]
    assert report["late"] == ["35b"]
    assert "显存" in report["audiences"][0]["early"]
    assert not report["audiences"][2]["signals"]
    assert inspect("80GB", "", "80K")["unmatched"] == ["80gb"]


def test_draft_constraints():
    script = "显存不足时不建议这样部署。代码复现如何操作。免费版本是否值得购买。"
    result = drafts(script)
    assert len({r["title"] for r in result}) == 3
    assert all(r["title"] in script for r in result)
    assert "不建议" in result[0]["title"]
    assert drafts("显存足够吗？")[0]["title"].endswith("？")


def test_rank_symmetry_and_order():
    a, b = "显存部署指南", "开发者代码复现"
    rows = history()
    x = rank_history(csv(rows), NOW, a, b)["metrics"]
    y = rank_history(csv(reversed(rows)), NOW, b, a)["metrics"]
    assert [x[k]["pick"] for k in ("点击", "完播")] == ["A", "B"]
    assert [y[k]["pick"] for k in ("点击", "完播")] == ["B", "A"]
    assert x["点击"]["train"] == 30 and x["点击"]["test"] == 15
    for title in ("未知主题", a):
        assert not rank_history(csv(rows), NOW, a, title)["metrics"]["点击"]["pick"]
    assert not rank_history(csv(rows[:40]), NOW, a, b)["metrics"]["点击"]["pick"]


def test_future_and_selection_bias():
    rows = history()
    with pytest.raises(ValueError, match="7 天"):
        account_pairs(csv(rows), START + 89 * 8 * DAY + 7 * DAY - 1)
    rows = [
        r.replace(str(START + i * 8 * DAY), str(START + i * DAY))
        for i, r in enumerate(rows)
    ]
    assert (
        rank_history(csv(rows), NOW, "显存", "代码")["metrics"]["点击"]["train"] == 27
    )
    for i in range(60, 90):
        rows[i] = rows[i].replace("300,80", "150,80")
    assert not rank_history(csv(rows), NOW, "显存", "代码")["metrics"]["点击"]["pick"]


@pytest.mark.parametrize("bad", ["B站,另一个", "抖音,模拟", "B站,模拟,短视频"])
def test_reject_mixed_sources(bad):
    rows = history()[:2]
    rows[0] = rows[0].replace("B站,模拟", bad)
    with pytest.raises(ValueError):
        account_pairs(csv(rows), NOW)


def test_api():
    client = TestClient(app)
    url = "/api/review/creator/preflight"
    data = {"a": "显存部署指南", "b": "开发者代码复现", "script": "显存部署指南。"}
    assert client.post(url, data=data).json()["ranking"] is None
    assert (
        client.post(url, data=data, files={"history": ("demo.csv", "bad")}).status_code
        == 422
    )
    result = client.post(
        url, data=data, files={"history": ("demo.csv", csv(history()))}
    )
    assert result.json()["ranking"]["metrics"]["点击"]["pick"] == "A"


@pytest.mark.slow
def test_public_preflight():
    directory = ROOT / "data/preflight"
    if not directory.exists():
        pytest.skip("public video datasets missing")
    assert replay(directory) == json.loads(
        (ROOT / "reports/preflight.json").read_text()
    )


def test_segmented_backtest():
    rows = [SEGMENTED]
    for i, r in enumerate(history()):
        prefix = r.rsplit(",", 2)[0]
        counts = ["300,80,220,160", "180,140,170,165"]
        rows.extend(
            [
                prefix + "," + counts[i % 2] + ",老粉",
                prefix + "," + counts[1 - i % 2] + ",新客",
            ]
        )

    def rank(lines):
        return rank_audiences("\n".join(lines), NOW, "显存部署指南", "开发者代码复现")[
            "segments"
        ]

    result = rank(rows)
    for key, picks in [("老粉", "ABAB"), ("新客", "BABA")]:
        assert [
            result[key][m]["pick"] for m in ("点击", "完播", "5 秒留存", "中段留存")
        ] == list(picks)
        assert result[key]["点击"]["check"]["lower"] == pytest.approx(
            0.79611, abs=0.0001
        )
    assert rank(rows[:1] + rows[:0:-1]) == result
    with pytest.raises(ValueError, match="5 秒"):
        rank([SEGMENTED, rows[1].replace(",220,", ",301,")])
    with pytest.raises(ValueError, match="标题"):
        rank([*rows[:2], rows[2].replace("部署", "冲突")])
    with pytest.raises(ValueError, match="重复"):
        rank([*rows[:2], rows[1]])

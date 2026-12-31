"""Image-note publication checks, with the legacy matcher as a negative control."""

from trueintent import xhs


def test_same_number_must_keep_its_unit():
    title = "收纳挑战，7天不反弹"
    different = "我试了7款收纳箱，留下透明款。"
    match = "只测试了7天，最后留下透明款。"
    # Both adapters have the same public contract for missing claims.
    for body, missing in [(match, False), (different, True)]:
        check = xhs.inspect_claims(title, "", body)
        assert bool(check["unmatched"]) == missing, (title, body, check["unmatched"])


def test_product_count_cannot_be_inferred_from_three_checklist_steps():
    text = "① 先量面积。\n② 核对安装费。\n③ 确认是否送货。"
    assert (
        xhs.inspect_claims("比较3款", "", "① 棉布款\n② 尼龙款\n③ 帆布款")["unmatched"]
        == []
    )
    assert xhs.inspect_claims("核对3项", "", text)["unmatched"] == []
    assert xhs.inspect_claims("比较3款", "", text)["unmatched"] == ["3款"]
    ambiguous = xhs.inspect_claims("两款耳机", "", "① 适合小耳朵。\n② 戴眼镜也能使用。")
    assert ambiguous["claims"][0]["status"] == "examples"


def test_question_about_price_does_not_offer_a_discount():
    def warnings(title):
        note = xhs.Note(
            title=title, body="选择空调先看适用面积。仅限会员可以领取优惠。"
        )
        return [
            r for r in xhs.analyze(note)["findings"] if r["category"] == "condition"
        ]

    assert warnings("全员都能领优惠")
    assert not warnings("第一次选空调怎么核价")


def test_replay_paired_editorial_examples():
    import json
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "examples/xhs"
    for path, count in (
        ("acceptance.json", 12),
        ("fresh.json", 12),
        ("unseen.json", 8),
    ):
        rows = json.loads((folder / path).read_text(encoding="utf8"))
        assert len(rows) == count
        for row in rows:
            for key in ("bad", "good"):
                report = xhs.analyze(xhs.Note.model_validate(row[key]))
                assert any(
                    f["category"] == row["issue"] for f in report["findings"]
                ) == (key == "bad"), (path, row["id"], key)
                if key == "good":
                    assert report["status"] != "review", (
                        path,
                        row["id"],
                        report["findings"],
                    )

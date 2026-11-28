import pandas as pd
import pytest

from marketbench.hillstrom import analyze


def test_hillstrom_differences_use_randomized_customer_denominators():
    rows = pd.DataFrame({
        "segment": ["No E-Mail"] * 3 + ["Mens E-Mail"] * 3 + ["Womens E-Mail"] * 3,
        "visit": [0, 0, 1, 0, 1, 1, 0, 0, 1],
        "conversion": [0, 0, 1, 0, 0, 1, 0, 0, 0],
        "spend": [0, 0, 9, 0, 0, 12, 0, 0, 0],
    })
    report = analyze(rows)
    assert report["arms"]["No E-Mail"]["rows"] == 3
    assert report["effects_vs_no_email"]["Mens E-Mail"]["visit"]["difference"] == pytest.approx(1 / 3)
    assert report["effects_vs_no_email"]["Mens E-Mail"]["spend"]["difference"] == pytest.approx(1)
    assert report["effects_vs_no_email"]["Womens E-Mail"]["conversion"]["difference"] == pytest.approx(-1 / 3)


def test_hillstrom_rejects_inconsistent_purchase_funnel():
    rows = pd.DataFrame({
        "segment": ["No E-Mail", "Mens E-Mail", "Womens E-Mail"],
        "visit": [0, 1, 0], "conversion": [1, 1, 0], "spend": [2, 3, 0],
    })
    with pytest.raises(ValueError, match="不一致"):
        analyze(rows)

from pathlib import Path

import pandas as pd
import pytest

from marketbench.creative import evaluate, prepare_pairs


def test_same_image_pairing_and_risk_exclusion():
    rows = [
        ("safe", "2014-02-01", "image-a", "Title A", 100, 5),
        ("safe", "2014-02-01", "image-a", "Title B", 120, 8),
        ("risk", "2013-07-01", "image-b", "Title C", 100, 5),
        ("risk", "2013-07-01", "image-b", "Title D", 100, 6),
        ("different-images", "2014-02-01", "image-c", "Title E", 100, 5),
        ("different-images", "2014-02-01", "image-d", "Title F", 100, 6),
    ]
    frame = pd.DataFrame(rows, columns=["clickability_test_id", "created_at", "eyecatcher_id", "headline", "impressions", "clicks"])
    frame["lede"] = "Article body"
    pairs, quality = prepare_pairs(frame)
    assert pairs["test_id"].tolist() == ["safe"]
    assert quality["excluded_tests_unsafe_or_unknown_date"] == 1
    assert pairs.iloc[0]["clicks_a"] == 5
    assert pairs.iloc[0]["clicks_b"] == 8


def test_pair_selection_does_not_use_exposure_or_click_outcomes():
    frame = pd.DataFrame({
        "clickability_test_id": ["test"] * 3,
        "created_at": ["2014-02-01"] * 3,
        "eyecatcher_id": ["image"] * 3,
        "headline": ["Alpha", "Beta", "Gamma"],
        "impressions": [100, 200, 300],
        "clicks": [1, 2, 3],
        "lede": ["Article body"] * 3,
    })
    initial, _ = prepare_pairs(frame)
    frame["impressions"] = [300, 200, 100]
    frame["clicks"] = [30, 20, 10]
    changed, _ = prepare_pairs(frame)
    assert initial[["headline_a", "headline_b"]].to_dict("records") == changed[["headline_a", "headline_b"]].to_dict("records") == [{"headline_a": "Alpha", "headline_b": "Beta"}]


@pytest.mark.slow
def test_upworthy_exploratory_dataset_split_and_metrics():
    path = Path(__file__).resolve().parents[2] / "data" / "upworthy" / "exploratory.csv"
    if not path.exists():
        pytest.skip("Upworthy exploratory CSV not downloaded")
    result = evaluate(path.read_bytes())
    assert result["dataset_quality"]["source_rows"] == 22666
    assert result["split"]["overlapping_test_ids"] == 0
    assert result["split"]["overlapping_article_groups"] == 0
    assert result["split"]["overlapping_exact_headlines"] == 0
    assert result["baselines"]["pairwise_tfidf_logistic"]["macro_observed_regret_percentage_points"] >= 0

from pathlib import Path

import pandas as pd
import pytest

from marketbench.intent import evaluate


@pytest.mark.slow
def test_taobao_intent_real_file():
    path = Path(__file__).resolve().parents[2] / "data" / "taobao" / "umap2020_TSD_Wang.csv"
    if not path.exists():
        pytest.skip("Taobao survey CSV not downloaded")
    result = evaluate(path.read_bytes())
    assert result["rows"] == 11383
    assert result["clicked_count"] == 202
    assert result["purchased_or_cart_count"] == 10
    assert result["split"]["overlapping_item_ids"] == 0
    assert result["baselines"]["human_purchase_intention_logistic"]["log_loss"] < result["baselines"]["historical_click_frequency"]["log_loss"]
    assert sum(row["respondents"] for row in result["clicked_by_intent_level"]) == 11383


def test_taobao_intent_rejects_duplicate_users():
    path = Path(__file__).resolve().parents[2] / "data" / "taobao" / "umap2020_TSD_Wang.csv"
    if not path.exists():
        pytest.skip("Taobao survey CSV not downloaded")
    frame = pd.read_csv(path).head(2)
    frame.loc[1, "UserId"] = frame.loc[0, "UserId"]
    with pytest.raises(ValueError, match="同一用户"):
        evaluate(frame.to_csv(index=False).encode())

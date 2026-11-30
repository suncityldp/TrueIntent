from pathlib import Path

import pytest

from marketbench.uplift import evaluate


@pytest.mark.slow
def test_hillstrom_policy_evaluation():
    path = Path(__file__).resolve().parents[2] / "data" / "hillstrom" / "hillstrom.csv.gz"
    if not path.exists():
        pytest.skip("Hillstrom CSV not downloaded")
    result = evaluate(path.read_bytes())
    assert result["rows"] == 64000
    assert result["split"]["test_rows"] == 16000
    assert set(result["test_arm_observed_rates"]) == {"No E-Mail", "Mens E-Mail", "Womens E-Mail"}
    assert sum(row["users"] for row in result["test_arm_observed_rates"].values()) == 16000
    assert "conversion" not in result["pre_treatment_features"]
    assert result["evaluation_status"] == "exploratory"

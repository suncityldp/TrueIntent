from pathlib import Path

import pytest

from marketbench.persona import evaluate


@pytest.mark.slow
def test_twin_human_retest_real_files():
    path = Path(__file__).resolve().parents[2] / "data" / "twin" / "twin-wave-baseline-input.zip"
    if not path.exists():
        pytest.skip("Twin wave files not downloaded")
    result = evaluate(path.read_bytes())
    assert result["participants"] == 2058
    assert result["eligible_choice_columns"] == 108
    assert result["split"]["test_participants"] == 515
    assert result["test_answer_cells"] > 40000
    assert result["baselines"]["own_earlier_answer"]["participant_macro_accuracy"] > result["baselines"]["training_population_question_mode"]["participant_macro_accuracy"]
    assert len(result["question_scores"]) == 108


def test_twin_rejects_non_dataset_zip():
    with pytest.raises(ValueError, match="压缩包须包含"):
        evaluate(b"not a zip")

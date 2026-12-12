import json
from itertools import product
from pathlib import Path

import numpy as np
import pytest
from trueintent.decision import winner_shortlist

from scripts.evaluate_winners import compare, replay


def shortlist(scores, draws):
    return winner_shortlist(scores, draws, np.maximum.reduce(list(draws.values())))


def test_redundant_winners_do_not_take_both_slots():
    scores = {"a": 0.5, "b": 0.4, "c": 0.3}
    draws = {"a": np.array([1, 1, 1, 0]), "b": np.array([1, 1, 0, 0]), "c": np.array([0, 0, 0, 1])}
    s = shortlist(scores, draws)
    assert s["win_or_tie"] == {"a": 0.75, "b": 0.5, "c": 0.25}
    assert s["mean_top_two"] == ["a", "b"]
    assert s["outside_top_two_risk"] == 0.25
    assert s["picks"] == [
        {"arm": "a", "cumulative_hit": 0.75},
        {"arm": "c", "cumulative_hit": 1},
        {"arm": "b", "cumulative_hit": 1},
    ]
    result = {"net_rates": scores, "shortlist": s}
    for final, gained, lost in [
        ({"a": 0, "b": 0, "c": 1}, 1, 0),
        ({"a": 0, "b": 1, "c": 0}, 0, 1),
        ({"a": 0, "b": 1, "c": 1}, 0, 0),
    ]:
        counts = compare(result, final, 2)
        assert (counts["recovered"], counts["displaced"]) == (gained, lost)


def test_all_small_binary_draws_including_ties():
    scores = {"z": 0.5, "x": 0.5, "y": 0.5}
    for bits in product((0, 1), repeat=6):
        draws = {k: np.array(bits[2 * i : 2 * i + 2]) for i, k in enumerate(scores)}
        s = shortlist(scores, draws)
        assert s == shortlist(dict(reversed(scores.items())), dict(reversed(draws.items())))
        assert s["mean_top_two"] == ["x", "y"]
        winners = [
            {k for k, v in draws.items() if v[i] == max(a[i] for a in draws.values())} for i in range(2)
        ]
        assert s["outside_top_two_risk"] == sum(w == {"z"} for w in winners) / 2
        chosen = set()
        for pick in s["picks"]:
            arm = pick["arm"]
            assert arm not in chosen
            hit = max(sum(bool(w & (chosen | {k})) for w in winners) for k in scores.keys() - chosen)
            chosen.add(arm)
            assert sum(bool(w & chosen) for w in winners) == hit
            assert pick["cumulative_hit"] == hit / 2
        assert chosen == scores.keys()


@pytest.mark.slow
def test_winner_replay():
    root = Path(__file__).resolve().parents[2]
    directory = root / "data/cascade"
    hashes = json.loads((root / "reports/winner-hashes.json").read_text())
    if not all((directory / name).exists() for name in hashes):
        pytest.skip("CASCADE winner slices not present")
    data = replay(directory)
    diagnostic = data["diagnostic"]["72"]
    assert diagnostic["top_1"]["groups"] == 149
    assert diagnostic["top_2"]["groups"] == 126
    assert diagnostic["top_2"]["baseline_hits"] == 88
    expected = json.loads((root / "reports/winner-results.json").read_text())
    for label, windows in data.items():
        for hours, groups in windows.items():
            for key, result in groups.items():
                assert result == expected[label][hours][key]
                assert (
                    result["joint_hits"] - result["baseline_hits"]
                    == result["recovered"] - result["displaced"]
                )

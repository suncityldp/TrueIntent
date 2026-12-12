from itertools import combinations, product

import pytest
from scripts.replay_title_decisions import decode, trial_gain


def test_exact_gain_matches_every_small_pilot():
    for ca, cb, k, base in product(range(5), range(5), (1, 2, 3), (-1, 1)):
        pilots = list(combinations(range(4), k))
        total = 0
        for a, b in product(pilots, repeat=2):
            x = sum(i < ca for i in a)
            y = sum(i < cb for i in b)
            choice = base if x == y else (1 if x > y else -1)
            total += 500 * (choice - base) * ((ca - x) - (cb - y)) / (4 - k)
        assert trial_gain(4, ca, 4, cb, base, k) == pytest.approx(total / len(pilots) ** 2, abs=1e-10)


def test_blind_vote_order_and_duplicates():
    mapping = {o: {"batch_id": "one", "test_id": "t", "order": o} for o in ("ab", "ba")}

    def batch(a, b):
        return {
            "protocol_version": "v",
            "kind": "pairwise",
            "batch_id": "one",
            "results": [{"item_id": "ab", "preferred_label": a}, {"item_id": "ba", "preferred_label": b}],
        }

    vals = {"Option 1": 1, "Option 2": -1, "neither": 0}
    for a, b in product(vals, repeat=2):
        assert decode([batch(a, b)], mapping, ["t"], "v").tolist() == [vals[a] - vals[b]]
    with pytest.raises(ValueError):
        decode([], mapping, ["t"], "v")
    with pytest.raises(ValueError):
        decode([batch(a, b)] * 2, mapping, ["t"], "v")

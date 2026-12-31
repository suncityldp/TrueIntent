"""Verify advertised amounts as read by each customer, including unknown profiles."""

from decimal import Decimal
from itertools import product
from random import Random

import pytest
from trueintent.offer_repair import alternatives, synthesize

PROFILES = tuple(f"{i:03b}" for i in range(8))
WORDS = (("非会员", "会员"), ("未领券", "已领券"), ("未交旧", "已交旧"))


def read_copy(text):
    observed = {}
    for clause in text.split("；") if text else []:
        audience, price = clause.split("到手价")
        assert price.endswith("元")
        fen = Decimal(price[:-1]) * 100
        assert fen == int(fen)
        requirements = set() if audience == "全员" else set(audience.split("且"))
        matched = []
        for key in PROFILES:
            facts = {WORDS[i][int(bit)] for i, bit in enumerate(key)}
            if requirements <= facts:
                assert key not in observed, "customer matches two conflicting tiers"
                observed[key] = int(fen)
                matched.append(key)
        assert matched, "impossible audience"
    return observed


def test_fix_omitted_membership_without_overcharging_members():
    prices = {p: 249900 if p[0] == "1" else 299901 for p in PROFILES}
    result = synthesize(prices)
    assert result["text"] == "非会员到手价2999.01元；会员到手价2499元"
    assert [tier["pattern"] for tier in result["tiers"]] == ["0**", "1**"]
    assert read_copy(result["text"]) == prices
    assert synthesize(dict(reversed(list(prices.items())))) == result


def test_no_extension_to_unobserved_customers_or_diagonal_pairs():
    assert synthesize({}) == {"text": "", "tiers": []}
    assert synthesize({"100": 0, "110": 0})["text"] == "会员且未交旧到手价0元"
    two = synthesize({"101": 249900, "110": 249900})
    assert (
        two["text"]
        == "会员且未领券且已交旧到手价2499元；会员且已领券且未交旧到手价2499元"
    )
    equal = synthesize(dict.fromkeys(PROFILES, 1))
    assert equal["text"] == "全员到手价0.01元"
    assert synthesize({"011": 9_007_199_254_740_991})["text"].endswith(
        "90071992547409.91元"
    )


def independent_optimum():
    """Enumerate subsets bottom up. A Cartesian subset is writable as one tier."""
    best = {0: (0, 0, ())}
    for mask in range(1, 256):
        group = [p for i, p in enumerate(PROFILES) if (1 << i) & mask]
        dims = [set(col) for col in zip(*group, strict=True)]
        if len(group) == len(list(product(*dims))):
            key = "".join(next(iter(d)) if len(d) == 1 else "*" for d in dims)
            best[mask] = (1, 3 - key.count("*"), (key,))
            continue
        candidates = []
        a = (mask - 1) & mask
        while a:
            b = a ^ mask
            x, y = best[a], best[b]
            candidates.append((x[0] + y[0], x[1] + y[1], tuple(sorted(x[2] + y[2]))))
            a = (a - 1) & mask
        best[mask] = min(candidates)
    return best


def test_minimal_partition_all_256_coverage_sets_and_500_mixed_prices():
    optimum = independent_optimum()
    rng = Random(1703)
    sets = [
        {p: 1 for i, p in enumerate(PROFILES) if mask & (1 << i)} for mask in range(256)
    ]
    for _ in range(500):
        sets.append(
            {
                p: rng.choice((0, 1, 280050, 280051))
                for p in PROFILES
                if rng.randrange(4)
            }
        )
    for prices in sets:
        result = synthesize(prices)
        assert read_copy(result["text"]) == prices
        optimum_patterns = []
        for price in set(prices.values()):
            mask = sum(1 << i for i, p in enumerate(PROFILES) if prices.get(p) == price)
            optimum_patterns.extend(optimum[mask][2])
        assert [t["pattern"] for t in result["tiers"]] == sorted(optimum_patterns)
        for tier in result["tiers"]:
            assert read_copy(tier["text"]) == dict.fromkeys(
                tier["profiles"], tier["amount_fen"]
            )


def test_cheaper_evidenced_paths_never_downgrade_or_change_membership():
    amounts = {"000": 20000, "010": 19999, "001": 19999, "011": 17000, "111": 5}
    assert alternatives("000", amounts) == [
        {"profile": "010", "add": ["coupon"], "amount_fen": 19999, "delta_fen": 1},
        {"profile": "001", "add": ["trade_in"], "amount_fen": 19999, "delta_fen": 1},
        {
            "profile": "011",
            "add": ["coupon", "trade_in"],
            "amount_fen": 17000,
            "delta_fen": 3000,
        },
    ]
    assert alternatives("010", amounts) == [
        {"profile": "011", "add": ["trade_in"], "amount_fen": 17000, "delta_fen": 2999}
    ]
    assert not alternatives("100", amounts)
    assert not alternatives("011", amounts)
    assert not alternatives("111", amounts)
    assert not alternatives("000", {"000": 0, "001": 0})
    assert not alternatives("010", {"010": 100, "001": 1, "000": 1})
    assert not alternatives("000", {"000": 200, "001": 201})


@pytest.mark.parametrize("bad", [True, None, 1.0, -1, "199", 2**53])
def test_invalid_prices_fail_before_planning(bad):
    with pytest.raises(ValueError):
        synthesize({"000": bad})
    with pytest.raises(ValueError):
        alternatives("000", {"000": 1000, "010": bad})


@pytest.mark.parametrize("bad", ["1010", "10*", "未知", 111, " 110", "110\n"])
def test_qualification_unknown_is_not_a_wildcard(bad):
    with pytest.raises(ValueError):
        synthesize({bad: 100})
    with pytest.raises(ValueError):
        alternatives(bad, {})

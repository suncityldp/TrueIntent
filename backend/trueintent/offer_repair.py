"""Rebuild a price block from customer-specific checkout observations.

The caller supplies only the in-scope, confirmed prices for one product and time.
Each key is membership, coupon and trade-in in that order. Missing observations
must stay absent, even if every observed customer paid exactly the same amount.
"""

from collections import defaultdict
from functools import lru_cache
from itertools import product
from typing import Annotated

from pydantic import Field, TypeAdapter

from .scan_v2 import Fen

Profile = Annotated[str, Field(strict=True, pattern=r"^[01]{3}$")]
_PROFILE = TypeAdapter(Profile)
_PRICES = TypeAdapter(dict[Profile, Fen])
_WORDS = (("非会员", "会员"), ("未领券", "已领券"), ("未交旧", "已交旧"))
_TARGETS = {
    "".join(pattern): frozenset(
        "".join(key)
        for key in product(*("01" if bit == "*" else bit for bit in pattern))
    )
    for pattern in product("*01", repeat=3)
}


def _rank(patterns: tuple[str, ...]):
    return len(patterns), sum(3 - p.count("*") for p in patterns), patterns


@lru_cache(maxsize=256)
def _partition(profiles: frozenset[str]) -> tuple[str, ...]:
    """Exact cover for a single price. Only the 256 possible sets are cached."""
    if not profiles:
        return ()
    # Every partition has one tier containing the first remaining profile.
    # Requiring the entire tier to fit prevents extrapolation and overlap.
    first = min(profiles)
    return min(
        (
            tuple(sorted((pattern, *_partition(profiles - matched))))
            for pattern, matched in _TARGETS.items()
            if first in matched and matched <= profiles
        ),
        key=_rank,
    )


def _statement(pattern: str, amount: int) -> str:
    audience = "且".join(
        words[int(bit)]
        for bit, words in zip(pattern, _WORDS, strict=True)
        if bit != "*"
    )
    yuan, cents = divmod(amount, 100)
    price = f"{yuan}.{cents:02}" if cents else str(yuan)
    return f"{audience or '全员'}到手价{price}元"


def synthesize(prices: dict[str, int]) -> dict:
    """Use the fewest exclusive tiers and then the fewest stated requirements."""
    groups = defaultdict(set)
    for profile, amount in _PRICES.validate_python(prices).items():
        groups[amount].add(profile)
    tiers = [
        {
            "pattern": pattern,
            "profiles": sorted(_TARGETS[pattern]),
            "amount_fen": amount,
            "text": _statement(pattern, amount),
        }
        for amount, profiles in groups.items()
        for pattern in _partition(frozenset(profiles))
    ]
    tiers.sort(key=lambda item: item["pattern"])
    return {"text": "；".join(tier["text"] for tier in tiers), "tiers": tiers}


def alternatives(profile: str, prices: dict[str, int]) -> list[dict]:
    """Compare cash outlay only. A trade-in also gives up an asset of unknown value."""
    current = _PROFILE.validate_python(profile)
    amounts = _PRICES.validate_python(prices)
    paid = amounts.get(current)
    if paid is None:
        return []
    routes = []
    for other, price in amounts.items():
        if price >= paid or other[0] != current[0]:
            continue
        if any(other[i] < current[i] for i in (1, 2)):
            continue
        add = [
            name
            for i, name in ((1, "coupon"), (2, "trade_in"))
            if other[i] != current[i]
        ]
        routes.append(
            {
                "profile": other,
                "add": add,
                "amount_fen": price,
                "delta_fen": paid - price,
            }
        )
    return sorted(routes, key=lambda r: (len(r["add"]), -r["delta_fen"], r["add"]))

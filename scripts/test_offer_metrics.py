"""Unit checks for the scoring apparatus. Uses invented miniature cases only."""

import json
from copy import deepcopy

import pytest
import verify_offer_check as metrics


def data():
    amounts = {p: 290000 if p[0] == "1" else 310000 for p in metrics.PROFILES}
    case = {
        "id": "z",
        "suite": "mixed",
        "stratum": "single",
        "copy": "到手价2900元",
        "observations": [{"profile": p, "amount_fen": v} for p, v in amounts.items()],
    }
    key = {
        "id": "z",
        "decision": "understated",
        "applicable": list(metrics.PROFILES),
        "affected": [
            {
                "profile": p,
                "promised_fen": 290000,
                "amount_fen": 310000,
                "gap_fen": 20000,
            }
            for p in ("000", "001", "010", "011")
        ],
        "worst_gap_fen": 20000,
        "promised_by_profile": dict.fromkeys(metrics.PROFILES, 290000),
    }
    return case, key, amounts


def test_strong_single_and_ineligible_exclusion():
    case, key, prices = data()
    item = {"input": case, "whole": metrics.old(case["copy"], prices, False)}
    assert metrics.score_case(item, key, "whole")["page_exact"]
    assert (
        metrics.old("仅限会员到手价2900元", prices, False)["decision"] == "consistent"
    )
    assert metrics.old(case["copy"], {}, False)["decision"] == "inconclusive"


def test_split_by_semicolons_only():
    _, _, prices = data()
    broad = "会员到手价2900元；非会员到手价3000元"
    assert metrics.old(broad, prices, False)["decision"] == "inconclusive"
    split = metrics.old(broad, prices, True)
    assert split["decision"] == "understated"
    assert split["worst_gap_fen"] == 10000 and len(split["affected"]) == 4
    assert (
        metrics.old(broad.replace("；", "，"), prices, True)["decision"]
        == "inconclusive"
    )


def test_one_cent_error_is_not_exact():
    case, key, prices = data()
    item = {"input": case, "new": metrics.old(case["copy"], prices, False)}
    item["new"]["affected"][0]["gap_fen"] += 1
    score = metrics.score_case(item, key, "new")
    assert not score["page_exact"]
    assert score["fp"] == score["fn"] == score["wrong_amount"] == 1
    assert score["tp"] == 3
    profiles = metrics.by_profile([score])
    assert profiles["000"]["recall"] == profiles["000"]["precision"] == 0
    assert profiles["001"]["recall"] == profiles["001"]["precision"] == 1
    assert profiles["111"]["recall"] is profiles["111"]["precision"] is None


def test_dropping_a_group_fails_even_if_verified():
    case, key, prices = data()
    item = {
        "input": case,
        "new": {"repair": {"verified": True}},
        "repair_recheck": metrics.old(
            "会员到手价2900元；非会员到手价3100元", prices, True
        ),
    }
    assert metrics.strict_repair(item, key)
    item["repair_recheck"]["rows"].pop()
    assert not metrics.strict_repair(item, key)


def test_no_ratio_if_both_baselines_miss(tmp_path):
    case, key, prices = data()
    baseline = metrics.old("会员到手价2900元，非会员到手价3000元", prices, False)
    result = {
        "z": {
            "input": case,
            "whole": baseline,
            "split": baseline,
            "new": metrics.old(case["copy"], prices, False),
        }
    }
    scored = metrics.score(result, {"z": key}, tmp_path)
    assert scored["mixed"]["ratios"] == {
        "whole": None,
        "split": None,
        "best_baseline": None,
    }
    assert scored["mixed"]["net_gain_against_best"] == 1
    whole = scored["mixed"]["methods"]["whole"]["profiles"]
    assert whole["by_profile"]["000"]["unknown"] == 1
    for metric in ("tp", "fp", "fn", "unknown"):
        assert sum(row[metric] for row in whole["by_profile"].values()) == whole[metric]


def test_key_rejected_on_invalid_observation():
    case, key, _ = data()
    case["observations"][0]["amount_fen"] = 390000
    with pytest.raises(ValueError):
        metrics.gold_check({"input": case}, key)


def test_complete_prediction_frozen_before_key(monkeypatch, tmp_path):
    case, key, amounts = data()
    root = tmp_path / "repo"
    for relative in (
        "backend/trueintent/scan_v2.py",
        "backend/trueintent/offer_check.py",
        "backend/trueintent/promo_compliance.py",
        "docs/offer-metrics.md",
        "scripts/verify_offer_check.py",
    ):
        path = root / relative
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
    monkeypatch.setattr(metrics, "ROOT", root)
    monkeypatch.setattr(
        metrics, "__file__", str(root / "scripts/verify_offer_check.py")
    )
    inputs = tmp_path / "inputs.json"
    gold = tmp_path / "gold.json"
    out = tmp_path / "out"
    metrics.save(inputs, [case])
    metrics.save(gold, [key])
    original = metrics.old(case["copy"], amounts, False)

    def pretend(record):
        return {"input": record, **{m: deepcopy(original) for m in metrics.METHODS}}

    monkeypatch.setattr(metrics, "predict", pretend)
    digest = metrics.digest

    def guarded(path):
        if path == gold:
            known = json.loads((out / "freeze.json").read_text(encoding="utf8"))
            assert digest(out / "predictions.json") == known["predictions_sha256"]
        return digest(path)

    monkeypatch.setattr(metrics, "digest", guarded)
    result = metrics.run(inputs, gold, out)
    assert result["mixed"]["ratios"]["whole"] == 1
    with pytest.raises(FileExistsError):
        metrics.run(inputs, gold, out)

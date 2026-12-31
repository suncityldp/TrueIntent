"""Freeze original, assisted and new storefront checks before opening the answer key."""

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

PROFILES = tuple(f"{n:03b}" for n in range(8))
METHODS = ("whole", "split", "new")
DECISIONS = ("understated", "consistent", "inconclusive")
STAMP = "2026-06-12T10:00:00+08:00"
FIELDS = ("profile", "promised_fen", "amount_fen", "gap_fen")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def index(path):
    records = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(records, list) and records, "文件需为非空数组")
    rows = {item["id"]: item for item in records}
    require(
        len(rows) == len(records)
        and all(isinstance(k, str) and k.strip() for k in rows),
        "编号重复或为空",
    )
    return rows


def observations(case):
    amounts = {}
    for item in case["observations"]:
        profile = item["profile"]
        amount = item["amount_fen"]
        require(
            profile in PROFILES
            and profile not in amounts
            and type(amount) is int
            and amount >= 0,
            f"{case['id']} 的凭证存在重复、无效客群或非整数金额",
        )
        amounts[profile] = amount
    return amounts


def request(profile, amount, copy):
    scope = {
        "platform": "jd",
        "shop": "example",
        "product_id": "product",
        "sku_id": "A",
        "specs": "标准款",
        "region": "北京",
        "channel": "app",
        "quantity": 1,
        "eligibility": profile,
        "period": "2026-06",
        "service": "默认服务",
    }
    proof = {
        "scope": scope,
        "source_kind": "verified_checkout",
        "source_ref": "receipt-" + profile,
        "evidence_id": "evidence-" + profile,
        "observed_at": STAMP,
        "review_state": "confirmed",
        "amount_fen": amount,
    }
    return {
        "scan_version": 2,
        "source_ref": "page",
        "observed_at": STAMP,
        "scope": scope,
        "visible_stimulus": {"display_title": copy},
        "qualifications": dict(
            zip(
                ("member", "coupon", "trade_in"),
                [x == "1" for x in profile],
                strict=True,
            )
        ),
        "evidence": [] if amount is None else [proof],
    }


def old_row(profile, amount, scans):
    candidates = []
    uncertain = False
    for scan in scans:
        criteria = scan["eligibility"]
        if criteria["eligible"] is False:
            continue
        price = scan["advertised_price_fen"]
        if price is None or (criteria["terms"] and criteria["eligible"] is None):
            uncertain = True
            continue
        candidates.append(scan)
    winner = min(candidates, key=lambda s: s["advertised_price_fen"], default=None)
    best = winner["advertised_price_fen"] if winner else None
    gap = None
    if winner and winner["verification_state"] == "verified":
        require(
            amount is not None
            and winner["verified_price_fen"] == amount
            and winner["gap_fen"] == amount - best,
            f"旧版核价输出与 {profile} 的独立凭证不符",
        )
        gap = winner["gap_fen"]
    if gap is not None:
        state = "understated" if gap > 0 else "consistent"
    elif not winner and not uncertain:
        state = "not_targeted"
    else:
        state = "unknown"
    return {
        "profile": profile,
        "promised_fen": best,
        "amount_fen": amount,
        "gap_fen": gap,
        "status": state,
    }


def old(copy, obs, split):
    from trueintent.scan_v2 import scan_v2

    parts = (
        [s.strip() for s in re.split(r"[；;\r\n]+", copy) if s.strip()]
        if split
        else [copy]
    )
    require(parts, "页面没有可核查的文字")
    rows = []
    details = {}
    for p in PROFILES:
        scans = [scan_v2(request(p, obs.get(p), s)) for s in parts]
        details[p] = scans
        rows.append(old_row(p, obs.get(p), scans))
    affected = [{k: r[k] for k in FIELDS} for r in rows if r["status"] == "understated"]
    promised = {
        r["profile"]: r["promised_fen"] for r in rows if r["promised_fen"] is not None
    }
    decision = (
        "understated"
        if affected
        else "inconclusive"
        if not promised or any(r["status"] == "unknown" for r in rows)
        else "consistent"
    )
    return {
        "decision": decision,
        "affected": affected,
        "promised_by_profile": promised,
        "worst_gap_fen": max(
            (r["gap_fen"] for r in affected),
            default=0 if decision == "consistent" else None,
        ),
        "rows": rows,
        "parts": parts,
        "detail": details,
    }


def predict(case):
    from trueintent.offer_check import assess, fixture_request

    obs = observations(case)
    text = case["copy"]
    require(
        case["suite"] in {"mixed", "challenge"}
        and case["stratum"] in {"single", "ladder", "uncertain"}
        and isinstance(text, str)
        and text.strip(),
        f"输入样本 {case['id']} 描述不完整",
    )
    original = old(text, obs, False)
    split = old(text, obs, True)
    new = assess(fixture_request(text, deepcopy(case["observations"])))
    repair = new.get("repair") or {}
    rerun = (
        assess(fixture_request(repair["text"], deepcopy(case["observations"])))
        if repair.get("text")
        else None
    )
    return {
        "input": case,
        "whole": original,
        "split": split,
        "new": new,
        "repair_recheck": rerun,
    }


def signature(row):
    require(
        row["profile"] in PROFILES and all(type(row[k]) is int for k in FIELDS[1:]),
        "受影响客群的价格必须为整数分",
    )
    return tuple(row[k] for k in FIELDS)


def gold_check(item, key):
    case = item["input"]
    real = observations(case)
    relevant = key["applicable"]
    target = {p: v for p, v in key["promised_by_profile"].items() if v is not None}
    require(
        set(relevant) == set(target)
        and set(relevant) <= set(PROFILES)
        and len(relevant) == len(set(relevant))
        and all(type(v) is int and v >= 0 for v in target.values()),
        f"{case['id']} 金标适用人群与金额表不符",
    )
    expected = sorted(
        (p, v, real[p], real[p] - v)
        for p, v in target.items()
        if p in real and real[p] > v
    )
    require(
        sorted(map(signature, key["affected"])) == expected,
        f"{case['id']} 金标差额与收银依据不符",
    )
    require(
        key["decision"] in DECISIONS
        and bool(expected) == (key["decision"] == "understated"),
        f"{case['id']} 金标结论与受影响组不符",
    )
    if expected:
        require(
            key["worst_gap_fen"] == max(t[-1] for t in expected),
            f"{case['id']} 金标最大差额不符",
        )


def strict_repair(item, key):
    proposal = item["new"].get("repair") or {}
    rerun = item.get("repair_recheck")
    if not (
        proposal.get("verified") is True
        and rerun
        and rerun["decision"] == "consistent"
        and not rerun["affected"]
    ):
        return False
    amounts = observations(item["input"])
    applicable = set(key["applicable"])
    if not applicable or not applicable <= amounts.keys():
        return False
    expected = {p: amounts[p] for p in applicable}
    after = {p: v for p, v in rerun["promised_by_profile"].items() if v is not None}
    rows = {row["profile"]: row for row in rerun["rows"]}
    if (
        after != expected
        or len(rows) != len(rerun["rows"])
        or set(rows) != set(PROFILES)
    ):
        return False
    for p, row in rows.items():
        if p in expected:
            if (
                row["status"] != "consistent"
                or row["amount_fen"] != amounts[p]
                or row["promised_fen"] != amounts[p]
                or row["gap_fen"] != 0
            ):
                return False
        elif row["status"] != "not_targeted":
            return False
    return True


def score_case(item, key, method):
    case = item["input"]
    pred = item[method]
    decision = pred["decision"]
    require(decision in DECISIONS, "无法识别预测结论")
    expected = Counter(map(signature, key["affected"]))
    found = Counter(map(signature, pred["affected"]))
    matched = expected & found
    hits = sum(matched.values())
    actual_groups = {p[0] for p in expected}
    named_groups = {p[0] for p in found}
    amount_wrong = len(actual_groups & named_groups) - hits
    unknown = {
        p
        for p in PROFILES
        if not any(
            row["profile"] == p
            and row["status"] in {"not_targeted", "understated", "consistent"}
            for row in pred["rows"]
        )
    }
    positive = key["decision"] == "understated"
    exact = positive and decision == "understated" and found == expected
    exact_worst = positive and pred.get("worst_gap_fen") == key["worst_gap_fen"]
    predicted_prices = {
        p: a for p, a in pred["promised_by_profile"].items() if a is not None
    }
    target = {p: a for p, a in key["promised_by_profile"].items() if a is not None}
    return {
        "id": case["id"],
        "suite": case["suite"],
        "stratum": case["stratum"],
        "method": method,
        "actual": key["decision"],
        "predicted": decision,
        "page_exact": exact if positive else None,
        "decision_correct": decision == key["decision"],
        "audience_prices_correct": predicted_prices == target,
        "worst_correct": exact_worst if positive else None,
        "gold_profiles": sum(expected.values()),
        "predicted_profiles": sum(found.values()),
        "tp": hits,
        "fn": sum((expected - found).values()),
        "fp": sum((found - expected).values()),
        "wrong_amount": amount_wrong,
        "extra_groups": len(named_groups - actual_groups),
        "missing_groups": len(actual_groups - named_groups),
        "unknown": len(unknown),
        "unknown_positives": len(unknown & actual_groups),
        "tp_groups": sorted(t[0] for t in matched.elements()),
        "fp_groups": sorted(t[0] for t in (found - expected).elements()),
        "fn_groups": sorted(t[0] for t in (expected - found).elements()),
        "unknown_groups": sorted(unknown),
        "repair_verified": strict_repair(item, key)
        if method == "new" and positive
        else None,
    }


def ratio(n, d):
    return n / d if d else None


def by_profile(rows):
    counts = {
        field: Counter(p for row in rows for p in row[field + "_groups"])
        for field in ("tp", "fp", "fn", "unknown")
    }
    return {
        p: {
            **{field: values[p] for field, values in counts.items()},
            "recall": ratio(counts["tp"][p], counts["tp"][p] + counts["fn"][p]),
            "precision": ratio(counts["tp"][p], counts["tp"][p] + counts["fp"][p]),
        }
        for p in PROFILES
    }


def report(rows):
    def ids(test):
        return [r["id"] for r in rows if test(r)]

    def total(field):
        return sum(r[field] or 0 for r in rows)

    confusion = {
        a: {
            b: sum(r["actual"] == a and r["predicted"] == b for r in rows)
            for b in DECISIONS
        }
        for a in DECISIONS
    }
    positive = sum(confusion["understated"].values())
    negative = sum(confusion["consistent"].values())
    assigned = total("predicted_profiles")
    truth = total("gold_profiles")
    failures = {
        "missed_or_imprecise_positive": ids(lambda r: r["page_exact"] is False),
        "wrong_decision": ids(lambda r: not r["decision_correct"]),
        "audience_or_price_error": ids(lambda r: not r["audience_prices_correct"]),
        "missed_worst": ids(lambda r: r["worst_correct"] is False),
        "false_alarm": ids(
            lambda r: r["actual"] == "consistent" and r["predicted"] == "understated"
        ),
        "false_clearance": ids(
            lambda r: r["actual"] == "understated" and r["predicted"] == "consistent"
        ),
        "false_certainty": ids(
            lambda r: r["actual"] == "inconclusive" and r["predicted"] != "inconclusive"
        ),
        "unresolved_repair": ids(lambda r: r["repair_verified"] is False),
    }
    result = {
        "pages": len(rows),
        "positive_pages": positive,
        "negative_pages": negative,
        "exact_positive_pages": total("page_exact"),
        "exact_positive_rate": ratio(total("page_exact"), positive),
        "correct_decisions": total("decision_correct"),
        "audience_prices_correct": total("audience_prices_correct"),
        "worst_correct": total("worst_correct"),
        "confusion": confusion,
        "false_alarm_pages": len(failures["false_alarm"]),
        "false_clearance_pages": len(failures["false_clearance"]),
        "false_certainty_pages": len(failures["false_certainty"]),
        "unknown_pages": sum(confusion[a]["inconclusive"] for a in DECISIONS),
        "profiles": {
            k: total(k)
            for k in (
                "gold_profiles",
                "predicted_profiles",
                "tp",
                "fp",
                "fn",
                "wrong_amount",
                "extra_groups",
                "missing_groups",
                "unknown",
                "unknown_positives",
            )
        }
        | {
            "cells": 8 * len(rows),
            "recall": ratio(total("tp"), truth),
            "precision": ratio(total("tp"), assigned),
            "by_profile": by_profile(rows),
        },
        "failure_ids": failures,
    }
    if rows[0]["method"] == "new":
        result["strict_repair_pages"] = total("repair_verified")
        result["strict_repair_rate"] = ratio(total("repair_verified"), positive)
    return result


def aggregate(rows):
    methods = {
        name: report([r for r in rows if r["method"] == name]) for name in METHODS
    }
    n = methods["new"]["exact_positive_pages"]
    ratios = {
        baseline: ratio(n, methods[baseline]["exact_positive_pages"])
        for baseline in METHODS[:-1]
    }
    ratios["best_baseline"] = ratio(
        n, max(methods[b]["exact_positive_pages"] for b in METHODS[:-1])
    )
    return {
        "methods": methods,
        "ratios": ratios,
        "net_gain_against_best": n
        - max(methods[b]["exact_positive_pages"] for b in METHODS[:-1]),
    }


def score(predictions, gold, out):
    require(predictions.keys() == gold.keys(), "输入编号和金标编号不一致，停止评分")
    rows = []
    for name, item in predictions.items():
        gold_check(item, gold[name])
        rows.extend(score_case(item, gold[name], method) for method in METHODS)
    suites = {}
    for suite in sorted({r["suite"] for r in rows}):
        group = [r for r in rows if r["suite"] == suite]
        suites[suite] = aggregate(group)
        suites[suite]["strata"] = {
            key: aggregate([r for r in group if r["stratum"] == key])
            for key in sorted({r["stratum"] for r in group})
        }
    with (out / "cases.csv").open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        for row in rows:
            name = row["id"]
            if name.lstrip().startswith(("=", "+", "-", "@")):
                row = {**row, "id": "'" + name}
            writer.writerow(row)
    return suites


def run(inputs, gold, out):
    out.mkdir(parents=True, exist_ok=False)
    file = out / "predictions.json"
    files = [
        Path(__file__).resolve(),
        ROOT / "docs/offer-metrics.md",
        ROOT / "backend/trueintent/scan_v2.py",
        ROOT / "backend/trueintent/offer_check.py",
        ROOT / "backend/trueintent/promo_compliance.py",
    ]
    before = {p.relative_to(ROOT).as_posix(): digest(p) for p in files}
    inputs_hash = digest(inputs)
    items = index(inputs)
    save(file, {name: predict(item) for name, item in items.items()})
    require(
        inputs_hash == digest(inputs)
        and all(digest(ROOT / p) == s for p, s in before.items()),
        "预测期间输入或源码发生变化",
    )
    frozen = {
        "frozen_utc": datetime.now(UTC).isoformat(),
        "pages": len(items),
        "inputs_sha256": inputs_hash,
        "predictions_sha256": digest(file),
        "source_sha256": before,
    }
    save(out / "freeze.json", frozen)
    require(
        json.loads((out / "freeze.json").read_text(encoding="utf8")) == frozen
        and digest(file) == frozen["predictions_sha256"],
        "预测冻结校验失败",
    )
    predictions = json.loads(file.read_text(encoding="utf8"))
    # Open the answer key for the first time only after all outputs are on disk.
    gold_hash = digest(gold)
    labels = index(gold)
    require(gold_hash == digest(gold), "评分时金标发生变化")
    suites = score(predictions, labels, out)
    save(
        out / "results.json",
        {"freeze": frozen, "gold_sha256": gold_hash, "suites": suites},
    )
    return suites


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("inputs", "gold", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    summary = run(args.inputs, args.gold, args.out)
    for name, stats in summary.items():
        print(
            name,
            {label: r["exact_positive_pages"] for label, r in stats["methods"].items()},
            "ratios",
            stats["ratios"],
        )

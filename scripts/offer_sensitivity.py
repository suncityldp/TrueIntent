"""Post-hoc analysis of old splitting strategies, reusing frozen blind predictions."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import verify_offer_check as metrics
from trueintent.scan_v2 import _clauses

ROOT = metrics.ROOT
BLIND = ROOT / "reports/offer-check/blind"
DATA = ROOT / "examples/offer-check/holdout"
OLD = ("whole", "split", "clauses", "guarded")


def load(predictions):
    frozen = json.loads((BLIND / "freeze.json").read_text("utf8"))
    previous = json.loads((BLIND / "results.json").read_text("utf8"))
    metrics.require(previous["freeze"] == frozen, "原报告冻结摘要不匹配")
    for name in (
        "scripts/verify_offer_check.py",
        "docs/offer-metrics.md",
        "backend/trueintent/scan_v2.py",
        "backend/trueintent/promo_compliance.py",
    ):
        metrics.require(
            metrics.digest(ROOT / name) == frozen["source_sha256"][name],
            f"原评分或对照依赖已变化 {name}",
        )
    if predictions.suffix == ".zip":
        with ZipFile(predictions) as archive:
            raw = archive.read("predictions.json")
    else:
        raw = predictions.read_bytes()
    items = json.loads(raw)
    metrics.require(
        hashlib.sha256(raw).hexdigest() == frozen["predictions_sha256"]
        and len(items) == frozen["pages"]
        and metrics.digest(DATA / "inputs.json") == frozen["inputs_sha256"]
        and metrics.index(DATA / "inputs.json")
        == {k: item["input"] for k, item in items.items()},
        "原预测或输入与盲测不一致",
    )
    return previous, items


def extra_predictions(item):
    case = item["input"]
    prices = metrics.observations(case)
    parts = _clauses(case["copy"])
    guarded = []
    for segment in item["split"]["parts"]:
        chunks = _clauses(segment)
        # Preserve a qualification-only fragment next to its amount.
        if chunks and all(any(c.isdigit() for c in part) for part in chunks):
            guarded.extend(chunks)
        else:
            guarded.append(segment)
    for method, chunks in (("clauses", parts), ("guarded", guarded)):
        pred = metrics.old("\n".join(chunks), prices, True)
        metrics.require(pred["parts"] == chunks, "对照分句发生二次变化")
        del pred["detail"]
        item[method] = pred


def audit(item, method, key):
    """Check that every reported positive really follows from its own receipt."""
    pred = item[method]
    amounts = metrics.observations(item["input"])
    prices = pred["promised_by_profile"]
    rows = pred["rows"]
    name = f"{key['id']} {method}"
    metrics.require(
        sorted(r["profile"] for r in rows) == list(metrics.PROFILES)
        and all(
            r["amount_fen"] == amounts.get(r["profile"])
            and r["promised_fen"] == prices.get(r["profile"])
            for r in rows
        ),
        f"{name} 客群价格或凭证不一致",
    )
    derived = sorted(
        (p, price, amounts[p], amounts[p] - price)
        for p, price in prices.items()
        if price is not None and p in amounts and amounts[p] > price
    )
    metrics.require(
        derived == sorted(metrics.signature(r) for r in pred["affected"])
        and derived
        == sorted(metrics.signature(r) for r in rows if r["status"] == "understated")
        and bool(derived) == (pred["decision"] == "understated")
        and pred["worst_gap_fen"]
        == max(
            (r[-1] for r in derived),
            default=0 if pred["decision"] == "consistent" else None,
        ),
        f"{name} 逐客群低报或最大差额不一致",
    )
    return metrics.score_case(item, key, method)


def summary(rows):
    methods = {}
    for method in (*OLD, "new"):
        selected = [r for r in rows if r["method"] == method]
        stats = metrics.report(selected)
        stats["exact_but_incomplete_tariff"] = [
            r["id"]
            for r in selected
            if r["page_exact"] and not r["audience_prices_correct"]
        ]
        stats["fp_on_inconclusive"] = sum(
            r["fp"] for r in selected if r["actual"] == "inconclusive"
        )
        methods[method] = stats
    hits = {method: stats["exact_positive_pages"] for method, stats in methods.items()}
    return {
        "methods": methods,
        "new_over_old": {k: metrics.ratio(hits["new"], hits[k]) for k in OLD},
        "net_gain_over_best": hits["new"] - max(hits[k] for k in OLD),
    }


def run(predictions, out):
    previous, items = load(predictions)
    for item in items.values():
        extra_predictions(item)
    labels = DATA / "gold.json"
    metrics.require(metrics.digest(labels) == previous["gold_sha256"], "原金标不匹配")
    gold = metrics.index(labels)
    metrics.require(gold.keys() == items.keys(), "金标编号与原预测不一致")
    rows = []
    for name, item in items.items():
        metrics.gold_check(item, gold[name])
        rows.extend(audit(item, method, gold[name]) for method in (*OLD, "new"))
    suites = {}
    for suite, original in previous["suites"].items():
        group = [r for r in rows if r["suite"] == suite]
        check = metrics.aggregate(group)
        metrics.require(
            check == {k: v for k, v in original.items() if k != "strata"},
            f"{suite} 原始三种方法复算不一致",
        )
        suites[suite] = summary(group)
        suites[suite]["strata"] = {
            label: summary([r for r in group if r["stratum"] == label])
            for label in original["strata"]
        }
        print(
            suite,
            {k: v["exact_positive_pages"] for k, v in suites[suite]["methods"].items()},
        )
    result = {
        "post_hoc": True,
        "script_sha256": metrics.digest(Path(__file__)),
        "blind_results_sha256": metrics.digest(BLIND / "results.json"),
        "blind_predictions_sha256": previous["freeze"]["predictions_sha256"],
        "gold_sha256": previous["gold_sha256"],
        "suites": suites,
    }
    out.mkdir(parents=True, exist_ok=False)
    with (out / "cases.csv").open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=[*rows[0], "parts"])
        writer.writeheader()
        for row in rows:
            if row["method"] in ("clauses", "guarded"):
                parts = items[row["id"]][row["method"]]["parts"]
                writer.writerow({**row, "parts": json.dumps(parts, ensure_ascii=False)})
    with (out / "results.json").open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        f.write("\n")
    return suites


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, default=BLIND / "predictions.zip")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.predictions, args.out)

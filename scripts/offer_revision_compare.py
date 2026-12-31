"""Can one automatically proposed replacement stand alone as the page's price block?"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import offer_sensitivity as sensitivity
import verify_offer_check as metrics
from trueintent.audit_batch import retest
from trueintent.scan_v2 import ScanV2, scan_v2

WORDS = (("非会员", "会员"), ("未领券", "已领券"), ("未交旧", "已交旧"))
PROFILES = metrics.PROFILES


def read_sign(text):
    """Decode only the two generators' output formats, independently of their parsers."""
    table = {}
    for clause in text.split("；"):
        match = re.fullmatch(r"(.*?)到手价([0-9]+)(?:\.([0-9]{1,2}))?元", clause)
        metrics.require(match, f"发现未覆盖的输出格式 {clause!r}")
        audience, yuan, cents = match.groups()
        conditions = set() if audience in ("", "全员") else set(audience.split("且"))
        assigned = []
        for p in PROFILES:
            labels = {words[int(bit)] for words, bit in zip(WORDS, p, strict=True)}
            if conditions <= labels:
                assigned.append(p)
                metrics.require(p not in table, f"候选价签客群重叠 {text!r}")
                table[p] = 100 * int(yuan) + int((cents or "").ljust(2, "0"))
        metrics.require(assigned, f"无可适用客群 {clause!r}")
    return table


def proposals(profile, amount, part):
    req = ScanV2.model_validate(metrics.request(profile, amount, part))
    scan = scan_v2(req)
    _, repair = retest(req, scan, None)
    return scan["usable_copy"], repair["text"] if repair else ""


def controls():
    # Outside the holdout, a universal single-price proposal really can pass.
    for p in PROFILES:
        first, second = proposals(p, 31901, "到手价299元")
        metrics.require(
            first == second and read_sign(second) == dict.fromkeys(PROFILES, 31901),
            "同价阳性控制失败",
        )
    pairs = read_sign("非会员到手价89.9元；会员到手价89.91元")
    metrics.require(
        pairs == {p: 8990 + int(p[0]) for p in PROFILES},
        "分人群一分差额控制失败",
    )


def evaluate(item, key):
    metrics.gold_check(item, key)
    case = item["input"]
    amounts = metrics.observations(case)
    sensitivity.extra_predictions(item)
    found = defaultdict(set)
    retested = set()
    combined = {}
    cache = {}
    for method in sensitivity.OLD:
        old = item[method]
        prices = {}
        for profile, amount in amounts.items():
            for index, part in enumerate(old["parts"]):
                if (profile, part) not in cache:
                    cache[profile, part] = proposals(profile, amount, part)
                usable, checked = cache[profile, part]
                if method in ("whole", "split"):
                    metrics.require(
                        usable == old["detail"][profile][index]["usable_copy"],
                        f"{case['id']} {profile} 旧稿与冻结输出不符",
                    )
                for text in {usable, checked} - {""}:
                    found[text].add(method)
                if checked:
                    retested.add(checked)
                    # Additional manual scenario. Preserve the source row's three
                    # qualification bits, only for the old method's own audience.
                    if profile in old["promised_by_profile"]:
                        price = read_sign(checked).get(profile)
                        metrics.require(price == amount, "旧稿与本客群的独立实付不一致")
                        prices[profile] = price
        combined[method] = prices
    target = set(key["applicable"])
    missing = target - amounts.keys()
    expected = {p: amounts[p] for p in target & amounts.keys()}

    def exact(table):
        return not missing and expected == table

    winners = [text for text in sorted(found) if exact(read_sign(text))]
    repair = item["new"].get("repair")
    new_text = repair["text"] if repair else ""
    new_pass = bool(new_text and exact(read_sign(new_text)))
    metrics.require(
        new_pass == metrics.strict_repair(item, key),
        f"{case['id']} 新稿字面复核与盲验复检不符",
    )
    return {
        "id": case["id"],
        "suite": case["suite"],
        "distinct_payments": len(set(expected.values())),
        "missing": sorted(missing),
        "old_candidates": {
            text: {
                "via": sorted(found[text]),
                "retested": text in retested,
                "unconditional": text.startswith("到手价") and "；" not in text,
            }
            for text in sorted(found)
        },
        "old_exact": winners,
        "manual_table_exact": [m for m, table in combined.items() if exact(table)],
        "manual_table_missing": {
            m: sorted(target - table.keys())
            for m, table in combined.items()
            if not exact(table)
        },
        "manual_table_extra": {
            m: sorted(table.keys() - target)
            for m, table in combined.items()
            if table.keys() - target
        },
        "new_text": new_text,
        "new_exact": new_pass,
    }


def summary(rows):
    return {
        "pages": len(rows),
        "multiple_payments": sum(r["distinct_payments"] >= 2 for r in rows),
        "missing_receipts": [r["id"] for r in rows if r["missing"]],
        "old_with_candidates": sum(bool(r["old_candidates"]) for r in rows),
        "old_distinct_per_page_total": sum(len(r["old_candidates"]) for r in rows),
        "old_retested_total": sum(
            c["retested"] for r in rows for c in r["old_candidates"].values()
        ),
        "old_unconditional_total": sum(
            c["unconditional"] for r in rows for c in r["old_candidates"].values()
        ),
        "old_exact": sum(bool(r["old_exact"]) for r in rows),
        "manual_by_method": {
            m: sum(m in r["manual_table_exact"] for r in rows) for m in sensitivity.OLD
        },
        "manual_any_method": sum(bool(r["manual_table_exact"]) for r in rows),
        "new_exact": sum(r["new_exact"] for r in rows),
    }


def run(out):
    controls()
    prior, items = sensitivity.load(sensitivity.BLIND / "predictions.zip")
    key_file = sensitivity.DATA / "gold.json"
    metrics.require(metrics.digest(key_file) == prior["gold_sha256"], "金标摘要不符")
    labels = metrics.index(key_file)
    metrics.require(labels.keys() == items.keys(), "页面编号不一致")
    rows = [
        evaluate(items[k], key)
        for k, key in labels.items()
        if key["decision"] == "understated"
    ]
    suites = {}
    for suite, original in prior["suites"].items():
        stats = summary([r for r in rows if r["suite"] == suite])
        ref = original["methods"]["new"]
        metrics.require(
            stats["pages"] == ref["positive_pages"]
            and stats["new_exact"] == ref["strict_repair_pages"],
            f"{suite} 复核页数与冻结盲验不一致",
        )
        suites[suite] = stats
    checks = [
        Path(__file__),
        Path(sensitivity.__file__),
        sensitivity.BLIND / "results.json",
        metrics.ROOT / "backend/trueintent/audit_batch.py",
    ]
    result = {
        "post_hoc": True,
        "source_sha256": {
            p.relative_to(metrics.ROOT).as_posix(): metrics.digest(p) for p in checks
        },
        "freeze": prior["freeze"],
        "gold_sha256": prior["gold_sha256"],
        "controls_passed": True,
        "suites": suites,
        "all_positive_pages": summary(rows),
        "rows": rows,
    }
    out.mkdir(parents=True, exist_ok=False)
    metrics.save(out / "results.json", result)
    print(json.dumps(result["all_positive_pages"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)

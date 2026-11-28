"""Randomized email campaign outcome audit on the public Hillstrom CSV."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SOURCE_SHA256 = "0e5893329d8b93cefecc571777672028290ab69865718020c78c7284f291aece"
CONTROL = "No E-Mail"
TREATMENTS = ("Mens E-Mail", "Womens E-Mail")
OUTCOMES = ("visit", "conversion", "spend")


def analyze(data: pd.DataFrame) -> dict:
    if set(data.segment) != {CONTROL, *TREATMENTS}:
        raise ValueError("随机实验分组不完整或含未知组")
    if data[list(OUTCOMES)].isna().any().any() or (data.spend < 0).any():
        raise ValueError("结果缺失或消费金额为负")
    for outcome in ("visit", "conversion"):
        if not data[outcome].isin([0, 1]).all():
            raise ValueError(f"{outcome} 必须为二元结果")
    if ((data.conversion > data.visit) | ((data.spend > 0) & (data.conversion == 0))).any():
        raise ValueError("购买、访问和消费记录不一致")

    grouped = {name: data.loc[data.segment == name] for name in (CONTROL, *TREATMENTS)}
    arms = {}
    for name, part in grouped.items():
        arms[name] = {
            "rows": len(part),
            "visits": int(part.visit.sum()),
            "conversions": int(part.conversion.sum()),
            "spend_total": float(part.spend.sum()),
            "visit_rate": float(part.visit.mean()),
            "conversion_rate": float(part.conversion.mean()),
            "spend_per_customer": float(part.spend.mean()),
        }
    effects = {}
    control = grouped[CONTROL]
    for treatment in TREATMENTS:
        treated = grouped[treatment]
        effects[treatment] = {}
        for outcome in OUTCOMES:
            difference = float(treated[outcome].mean() - control[outcome].mean())
            standard_error = float(np.sqrt(
                treated[outcome].var(ddof=1) / len(treated)
                + control[outcome].var(ddof=1) / len(control)
            ))
            effects[treatment][outcome] = {
                "difference": difference,
                "standard_error": standard_error,
                "normal_95pct_interval": [difference - 1.96 * standard_error,
                                          difference + 1.96 * standard_error],
            }
    return {
        "dataset_id": "hillstrom-email-rct",
        "evaluation_status": "public_randomized_experiment",
        "sampling_unit": "customer",
        "outcome_window": "two weeks after one email assignment",
        "rows": len(data),
        "arms": arms,
        "effects_vs_no_email": effects,
        "interval_method": "unadjusted difference in means; independent-arm normal 95% interval",
        "scope": "Apparel retailer email treatment by merchandise category; no email creative, item price, coupon terms, event timestamps, or per-exposure click logs",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Hillstrom 公开随机邮件实验对照")
    parser.add_argument("--source", type=Path, default=ROOT / "data/hillstrom/hillstrom.csv")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = args.source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != SOURCE_SHA256:
        raise ValueError("Hillstrom 原始 CSV 哈希不匹配")
    report = analyze(pd.read_csv(args.source))
    report["source_url"] = "http://www.minethatdata.com/Kevin_Hillstrom_MineThatData_E-MailAnalytics_DataMiningChallenge_2008.03.20.csv"
    report["source_sha256"] = digest
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()

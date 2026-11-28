"""Independently score frozen paid-user probabilities against aggregate counts."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np

from .evaluation import _probability, _read_csv


def _count(value: str, name: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须为非负整数") from exc
    if number < 0 or str(number) != value:
        raise ValueError(f"{name} 必须为非负整数")
    return number


def _all_rows_coverage(groups: list[str], covered: np.ndarray) -> tuple[int, int, float]:
    by_group = defaultdict(list)
    for group, hit in zip(groups, covered, strict=True):
        by_group[group].append(bool(hit))
    all_covered = sum(all(hits) for hits in by_group.values())
    return len(by_group), all_covered, all_covered / len(by_group)


def _metrics(paid: np.ndarray, visitors: np.ndarray, probabilities: np.ndarray, campaigns: list[str]) -> tuple[dict, np.ndarray]:
    clipped = np.clip(probabilities, 1e-15, 1 - 1e-15)
    losses = -(paid * np.log(clipped) + (visitors - paid) * np.log1p(-clipped))
    brier_sums = paid * (1 - probabilities) ** 2 + (visitors - paid) * probabilities ** 2
    by_campaign = defaultdict(list)
    for index, campaign in enumerate(campaigns):
        by_campaign[campaign].append(index)
    campaign_mae = []
    campaign_loss = []
    for indices in by_campaign.values():
        n = float(visitors[indices].sum())
        campaign_mae.append(abs(float((probabilities[indices] * visitors[indices]).sum() - paid[indices].sum())) / n)
        campaign_loss.append(float(losses[indices].sum()) / n)
    bins = np.minimum((probabilities * 10).astype(int), 9)
    ece = 0.0
    for index in range(10):
        mask = bins == index
        if mask.any():
            ece += abs(float(paid[mask].sum() - (probabilities[mask] * visitors[mask]).sum())) / float(visitors.sum())
    total = float(visitors.sum())
    return {
        "log_loss_per_visitor": float(losses.sum()) / total,
        "brier_score_per_visitor": float(brier_sums.sum()) / total,
        "ece_10_bins": ece,
        "campaign_macro_absolute_rate_error": float(np.mean(campaign_mae)),
        "campaign_macro_log_loss": float(np.mean(campaign_loss)),
        "observed_paid_rate": float(paid.sum()) / total,
        "predicted_paid_rate": float((probabilities * visitors).sum()) / total,
    }, losses


def evaluate(predictions: bytes, labels: bytes) -> dict:
    prediction_rows = _read_csv(predictions, {"id", "probability"}, "预测文件")
    label_rows = _read_csv(labels, {"id", "campaign_id", "paid_users", "unique_visitors"}, "聚合标签文件")
    by_id = {row["id"]: row for row in label_rows}
    prediction_ids = {row["id"] for row in prediction_rows}
    if prediction_ids != set(by_id):
        raise ValueError(f"预测与聚合标签 id 不一致：缺少标签 {len(prediction_ids - set(by_id))} 条，缺少预测 {len(set(by_id) - prediction_ids)} 条")
    has_baseline = "baseline_probability" in prediction_rows[0]
    if has_baseline != all("baseline_probability" in row for row in prediction_rows):
        raise ValueError("baseline_probability 列须在所有预测记录中一致")
    has_interval = "lower_probability" in prediction_rows[0] or "upper_probability" in prediction_rows[0]
    if has_interval and not all("lower_probability" in row and "upper_probability" in row for row in prediction_rows):
        raise ValueError("预测区间须同时包含 lower_probability 和 upper_probability 两列")

    paid = []
    visitors = []
    probabilities = []
    baselines = []
    campaigns = []
    experiments = []
    skus = []
    has_experiment = "experiment_id" in label_rows[0]
    has_sku = "sku_id" in label_rows[0]
    lowers = []
    uppers = []
    for row in prediction_rows:
        label = by_id[row["id"]]
        if not label["campaign_id"] or not label["campaign_id"].strip():
            raise ValueError("campaign_id 不能为空")
        count = _count(label["paid_users"], "paid_users")
        denominator = _count(label["unique_visitors"], "unique_visitors")
        if denominator == 0 or count > denominator:
            raise ValueError("每行须有独立访客且支付人数不能超过独立访客")
        paid.append(count)
        visitors.append(denominator)
        campaigns.append(label["campaign_id"])
        if has_experiment:
            experiment = label["experiment_id"]
            if experiment is None:
                raise ValueError("experiment_id 列存在缺失值")
            experiments.append(experiment.strip() or label["campaign_id"])
        if has_sku:
            if not label["sku_id"] or not label["sku_id"].strip():
                raise ValueError("sku_id 不能为空")
            skus.append(label["sku_id"])
        probabilities.append(_probability(row["probability"], "probability"))
        if has_baseline:
            baselines.append(_probability(row["baseline_probability"], "baseline_probability"))
        if has_interval:
            lower = _probability(row["lower_probability"], "lower_probability")
            upper = _probability(row["upper_probability"], "upper_probability")
            if lower > upper:
                raise ValueError("预测区间下界不能高于上界")
            lowers.append(lower)
            uppers.append(upper)
    y = np.asarray(paid, dtype=float)
    n = np.asarray(visitors, dtype=float)
    if not math.isfinite(float(n.sum())):
        raise ValueError("独立访客总数超出可计算范围")
    p = np.asarray(probabilities)
    metrics, losses = _metrics(y, n, p, campaigns)
    report = {
        "id": str(uuid4()), "created_at": datetime.now(timezone.utc).isoformat(),
        "task": "aggregate_paid_user_conversion", "primary_metric": "log_loss_per_visitor",
        "sampling_unit": "业务素材与统计窗口行；每行使用聚合成功/失败计数",
        "evaluation_status": "exploratory",
        "status_reason": "只复算独立输入的预测与计数；数据来源、预测冻结时点、去重口径及分组独立性仍需核验",
        "prediction_sha256": hashlib.sha256(predictions).hexdigest(), "label_sha256": hashlib.sha256(labels).hexdigest(),
        "rows": len(y), "campaigns": len(set(campaigns)), "unique_visitors": int(n.sum()), "paid_users": int(y.sum()),
        "metrics": metrics,
        "row_errors": [{"id": row["id"], "campaign_id": campaigns[index], "observed_paid_rate": float(y[index] / n[index]),
                        "predicted_paid_rate": float(p[index]), "absolute_rate_error": abs(float(p[index] - y[index] / n[index])),
                        "log_loss_per_visitor": float(losses[index] / n[index])}
                       for index, row in enumerate(prediction_rows)],
    }
    if has_interval:
        lower = np.asarray(lowers)
        upper = np.asarray(uppers)
        observed = y / n
        covered = (lower <= observed) & (observed <= upper)
        campaign_groups, campaign_hits, campaign_rate = _all_rows_coverage(campaigns, covered)
        report["prediction_interval_evaluation"] = {
            "target": "每个聚合统计行的观测支付用户数/独立访客数",
            "row_coverage": float(covered.mean()),
            "campaign_all_rows_coverage": campaign_rate,
            "mean_width": float(np.mean(upper - lower)),
            "rows_covered": int(covered.sum()), "campaign_groups": campaign_groups,
            "campaigns_all_rows_covered": campaign_hits,
            "note": "经验覆盖率；名义水平、校准分组、时间顺序与适用范围须结合训练清单核验",
        }
        if has_experiment:
            groups, hits, rate = _all_rows_coverage(experiments, covered)
            report["prediction_interval_evaluation"].update(
                experiment_groups=groups, experiments_all_rows_covered=hits, experiment_all_rows_coverage=rate)
        if has_sku:
            groups, hits, rate = _all_rows_coverage(skus, covered)
            report["prediction_interval_evaluation"].update(
                sku_groups=groups, skus_all_rows_covered=hits, sku_all_rows_coverage=rate)
        for index, row in enumerate(report["row_errors"]):
            row.update(interval_lower=float(lower[index]), interval_upper=float(upper[index]),
                       interval_covers_observed_rate=bool(covered[index]))
    if has_baseline:
        b = np.asarray(baselines)
        baseline_metrics, baseline_losses = _metrics(y, n, b, campaigns)
        report["baseline_metrics"] = baseline_metrics
        report["log_loss_gain_vs_baseline"] = baseline_metrics["log_loss_per_visitor"] - metrics["log_loss_per_visitor"]
        groups = sorted(set(campaigns))
        if len(groups) > 1:
            grouped = defaultdict(lambda: [0.0, 0.0])
            for index, campaign in enumerate(campaigns):
                grouped[campaign][0] += float(baseline_losses[index] - losses[index])
                grouped[campaign][1] += float(n[index])
            group_gain = np.array([grouped[group][0] for group in groups])
            group_visitors = np.array([grouped[group][1] for group in groups])
            rng = np.random.default_rng(42)
            bootstrapped = []
            for _ in range(1000):
                picked = rng.integers(0, len(groups), len(groups))
                bootstrapped.append(float(group_gain[picked].sum() / group_visitors[picked].sum()))
            report["paired_campaign_bootstrap_95pct_interval"] = np.quantile(bootstrapped, [0.025, 0.975]).tolist()
            report["bootstrap_unit"] = "campaign_id"
            report["bootstrap_repetitions"] = 1000
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="独立复算冻结的聚合支付率预测；不调用或训练模型")
    parser.add_argument("predictions", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.predictions.read_bytes(), args.labels.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)

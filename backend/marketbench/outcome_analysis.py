"""Reconcile saved exploratory intent ordering with later observed variant counts."""

from itertools import combinations


def analyze(result: dict, outcomes: list[dict], prediction_lock: dict | None) -> dict:
    variants = result["input"]["variants"]
    names = {variant["id"]: variant["name"] for variant in variants}
    summary = {variant["id"]: variant for variant in result["summary"]["variants"]}
    by_id = {row["variant_id"]: row for row in outcomes}
    observations = []
    for variant in variants:
        row = by_id.get(variant["id"])
        if row is None:
            continue
        visitors = row["unique_visitors"]
        exposures = row["exposure_count"]
        observations.append({
            "variant_id": variant["id"], "name": names[variant["id"]],
            "outcome_version_id": row.get("outcome_version_id"),
            "verification_status": row.get("verification_status", "user_provided"),
            "data_source": row["data_source"],
            "measurement_start": row["measurement_start"],
            "measurement_end": row["measurement_end"],
            "attribution_window": row["attribution_window"],
            "unique_visitors": visitors, "paid_users": row["paid_users"],
            "exposure_count": exposures, "click_count": row["click_count"],
            "observed_paid_rate": row["paid_users"] / visitors if visitors else None,
            "observed_ctr": row["click_count"] / exposures if exposures else None,
            "expected_intent_score": summary[variant["id"]]["expected_intent_score"],
        })
    report = {
        "experiment_id": result["id"], "analysis_version": "outcome-reconciliation-v1",
        "evaluation_status": "exploratory_user_provided",
        "prediction_lock_sha256": prediction_lock["snapshot_sha256"] if prediction_lock else None,
        "prediction_locked_at": prediction_lock["locked_at"] if prediction_lock else None,
        "prediction_snapshot_matches_lock": prediction_lock["matches_current_snapshot"] if prediction_lock else None,
        "variants_expected": len(variants), "outcomes_present": len(observations),
        "observations": observations,
        "prediction_error": None,
        "prediction_error_reason": "SSR 意向分数尚未校准为点击率或支付率，不能计算 CTR/CVR 预测误差或 Lift 误差",
    }
    if prediction_lock and not prediction_lock["matches_current_snapshot"]:
        report.update(status="prediction_snapshot_mismatch", reason="当前实验快照与预测锁定凭证不一致")
        return report
    if len(observations) != len(variants):
        report.update(status="incomplete_outcomes", reason="全部方案都录入结果后才能比较排序")
        return report
    scopes = {(row["measurement_start"], row["measurement_end"], row["attribution_window"], row["data_source"])
              for row in observations}
    if len(scopes) != 1:
        report.update(status="incomparable_observed_scope", reason="方案的统计窗口、归因窗口或数据来源不一致")
        return report
    if any(row["observed_paid_rate"] is None for row in observations):
        report.update(status="missing_paid_denominator", reason="全部方案须有非零独立访客数")
        return report
    if any(row["expected_intent_score"] is None for row in observations):
        report.update(status="missing_intent_score", reason="有方案缺少完整配对的 SSR 意向分数")
        return report

    predicted_best = max(row["expected_intent_score"] for row in observations)
    predicted_winners = [row["variant_id"] for row in observations if row["expected_intent_score"] == predicted_best]
    if len(predicted_winners) != 1:
        report.update(status="intent_tie", reason="意向分数并列，未形成唯一的事前初筛方案")
        return report
    selected = predicted_winners[0]
    observed_best = max(row["observed_paid_rate"] for row in observations)
    observed_winners = [row["variant_id"] for row in observations if row["observed_paid_rate"] == observed_best]
    selected_rate = next(row["observed_paid_rate"] for row in observations if row["variant_id"] == selected)
    reference_rate = observations[0]["observed_paid_rate"]
    for row in observations:
        row["observed_paid_rate_gap_vs_first_variant_percentage_points"] = 100 * (row["observed_paid_rate"] - reference_rate)
    compared = 0
    correct = 0
    for left, right in combinations(observations, 2):
        intent_difference = left["expected_intent_score"] - right["expected_intent_score"]
        paid_difference = left["observed_paid_rate"] - right["observed_paid_rate"]
        if intent_difference and paid_difference:
            compared += 1
            correct += int((intent_difference > 0) == (paid_difference > 0))
    report.update(
        status="descriptive_comparison", reason="仅比较用户提供的观测计数；未核验随机分配、流量可比性或预测锁定早于上线",
        selected_by_intent=selected, observed_paid_rate_winners=observed_winners,
        top_choice_matches_observed=selected in observed_winners,
        observed_decision_regret_percentage_points=100 * (observed_best - selected_rate),
        pairwise_direction_correct=correct, pairwise_direction_compared=compared,
        pairwise_direction_accuracy=correct / compared if compared else None,
    )
    return report

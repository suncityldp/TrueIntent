import csv
import hashlib
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

from marketbench.aggregate_evaluation import evaluate
from marketbench.business_data import BusinessRow, parse as parse_business_data, prediction_row_id
from marketbench.business_features import parse_feature_batch
from marketbench.business_predict import parse_inputs, predict
from marketbench.business_reconcile import observed_assigned_outcome_contrasts, observed_funnel_metrics, observed_paid_rate_contrasts, observed_ranking, reconcile
from marketbench.business_training import export
from test_business_features import feature_csv
from test_business_training import synthetic_rows


def fictional_outcomes(input_data: bytes, labeled: bool = False) -> bytes:
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(BusinessRow.model_fields))
    writer.writeheader()
    for index, row in enumerate(parse_inputs(input_data)):
        writer.writerow(row | {"exposure_count": 100, "click_count": 10 + index,
                               "unique_visitors": 20, "paid_users": 2 + index,
                               "data_source": "fictional-followup", "assigned_users": None,
                               "treatment_assignment": ("control" if index == 0 else "treatment") if labeled else None})
    return output.getvalue().encode("utf-8")


def test_observed_ranking_reports_only_comparable_variant_groups():
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    rows = [row | {"paid_users": 2 + index, "unique_visitors": 20,
                   "data_source": "fictional-followup"} for index, row in enumerate(parse_inputs(example.read_bytes()))]
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("id", "probability"))
    for row, probability in zip(rows, (0.2, 0.1)):
        writer.writerow((prediction_row_id(row), probability))
    report = observed_ranking(output.getvalue().encode(), rows)
    assert report["compared_groups"] == 1
    assert report["top_choice_agreement"] == 0
    assert report["macro_observed_decision_regret_percentage_points"] == pytest.approx(5)
    assert report["traffic_weighted_observed_decision_regret_percentage_points"] == pytest.approx(5)
    assert report["comparisons"][0]["selected_variant_id"] == "A"
    assert report["comparisons"][0]["observed_winner_variant_ids"] == ["B"]

    rows[1]["measurement_end"] = "2026-12-12"
    report = observed_ranking(output.getvalue().encode(), rows)
    assert report["status"] == "no_comparable_groups"
    assert report["skipped_groups"]["single_variant"] == 2
    rows[1]["measurement_end"] = "2026-12-11"
    tied = output.getvalue().replace(",0.2\r\n", ",0.1\r\n")
    assert observed_ranking(tied.encode(), rows)["skipped_groups"]["predicted_tie"] == 1


def test_segmented_outcomes_are_compared_within_each_segment():
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    rows = [row | {"segment_id": segment, "paid_users": 2 + index, "unique_visitors": 20,
                   "data_source": "fictional-followup", "treatment_assignment": "control" if index == 0 else "treatment"}
            for segment in ("urgent", "value") for index, row in enumerate(parse_inputs(example.read_bytes()))]
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("id", "probability"))
    for index, row in enumerate(rows):
        writer.writerow((prediction_row_id(row), 0.2 if index % 2 == 0 else 0.1))
    predictions = output.getvalue().encode()
    ranking = observed_ranking(predictions, rows)
    contrasts = observed_paid_rate_contrasts(predictions, rows)
    assert ranking["compared_groups"] == 2
    assert {comparison["segment_id"] for comparison in ranking["comparisons"]} == {"urgent", "value"}
    assert contrasts["compared_pairs"] == 2
    assert {comparison["segment_id"] for comparison in contrasts["comparisons"]} == {"urgent", "value"}


def test_extended_funnel_metrics_keep_denominators_and_money_separate():
    example = Path(__file__).resolve().parents[2] / "examples" / "business-outcome-extended-example.csv"
    rows = parse_business_data(example.read_bytes())["rows"]
    report = observed_funnel_metrics(rows)
    control, treatment = report["rows"]
    assert control["observed_ctr"] == pytest.approx(0.1)
    assert control["observed_add_to_cart_rate"] == pytest.approx(0.25)
    assert control["observed_paid_cvr"] == pytest.approx(0.1)
    assert control["observed_gmv_per_paid_order"] == "2999.00"
    assert treatment["observed_gmv_minus_refunds"] == "9196.75"
    assert treatment["observed_gmv_per_paid_order"] == "3099.00"
    assert treatment["currency_code"] == "CNY"
    assert treatment["observed_gmv_per_assigned_user"] is None
    rows[0]["assigned_users"] = 40
    assert observed_funnel_metrics(rows)["rows"][0]["observed_paid_per_assigned_user"] == pytest.approx(0.05)
    assert observed_funnel_metrics(rows)["rows"][0]["observed_gmv_per_assigned_user"] == "149.95"


def test_assigned_outcome_contrasts_use_assignment_denominators():
    example = Path(__file__).resolve().parents[2] / "examples" / "business-assigned-outcome-example.csv"
    parsed = parse_business_data(example.read_bytes())
    assert parsed["valid_rows"] == 2 and parsed["problems"] == []
    rows = parsed["rows"]
    report = observed_assigned_outcome_contrasts(rows)
    assert report["compared_pairs"] == 1
    assert report["causal_status"] == "randomization_unverified"
    pair = report["comparisons"][0]
    assert (pair["control_assigned_users"], pair["treatment_assigned_users"]) == (40, 50)
    assert pair["observed_paid_per_assigned_user_difference_percentage_points"] == pytest.approx(1)
    lower, upper = pair["observed_paid_per_assigned_user_difference_95pct_interval_percentage_points"]
    assert lower < 0 < upper
    assert pair["observed_paid_orders_per_assigned_user_difference"] == pytest.approx(0.01)
    assert pair["observed_gmv_per_assigned_user_difference"] == "35.99"
    assert pair["observed_gmv_minus_refunds_per_assigned_user_difference"] == "33.985"
    assert pair["currency_code"] == "CNY"

    rows[1]["currency_code"] = "USD"
    assert observed_assigned_outcome_contrasts(rows)["comparisons"][0]["observed_gmv_per_assigned_user_difference"] is None
    rows[1]["currency_code"] = "CNY"
    rows[1]["paid_order_count"] = None
    assert observed_assigned_outcome_contrasts(rows)["comparisons"][0]["observed_paid_orders_per_assigned_user_difference"] is None
    rows[1]["assigned_users"] = None
    assert observed_assigned_outcome_contrasts(rows)["skipped_groups_or_pairs"]["missing_or_zero_assignment_pairs"] == 1


def test_contribution_profit_requires_complete_same_currency_costs():
    example = Path(__file__).resolve().parents[2] / "examples" / "business-assigned-cost-outcome-example.csv"
    parsed = parse_business_data(example.read_bytes())
    assert parsed["problems"] == []
    assert parsed["quality"]["optional_outcome_coverage"]["total_cost"] == 2
    assert parsed["quality"]["complete_optional_outcome_totals"]["total_cost"] == "10000.00"
    rows = parsed["rows"]
    funnel = observed_funnel_metrics(rows)["rows"]
    assert funnel[0]["observed_contribution_profit"] == "1998.00"
    assert funnel[0]["observed_contribution_profit_per_assigned_user"] == "49.95"
    assert funnel[1]["observed_contribution_profit"] == "3196.75"
    pair = observed_assigned_outcome_contrasts(rows)["comparisons"][0]
    assert pair["observed_contribution_profit_per_assigned_user_difference"] == "13.985"

    rows[1]["currency_code"] = "USD"
    assert observed_assigned_outcome_contrasts(rows)["comparisons"][0]["observed_contribution_profit_per_assigned_user_difference"] is None
    rows[1]["currency_code"] = "CNY"
    rows[1]["total_cost"] = None
    assert observed_assigned_outcome_contrasts(rows)["comparisons"][0]["observed_contribution_profit_per_assigned_user_difference"] is None

    invalid = example.read_text(encoding="utf-8").replace(",control,4000.00", ",control,-1")
    assert parse_business_data(invalid.encode(), "invalid.csv")["problems"]
    no_currency = example.read_text(encoding="utf-8").replace(",CNY,虚构示例,40,control,4000.00", ",,虚构示例,40,control,4000.00")
    assert parse_business_data(no_currency.encode(), "invalid.csv")["problems"]


def test_future_forecast_reconciles_with_later_outcomes_and_preserves_sources(tmp_path):
    model_dir = tmp_path / "model"
    export(synthetic_rows(), "synthetic-sha", "experiment", model_dir, catboost_iterations=10,
           prediction_interval_alpha=0.25)
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    input_data = example.read_bytes()
    forecast_dir = tmp_path / "forecast"
    forecast = predict(input_data, model_dir, "logistic", forecast_dir)
    outcome_file = tmp_path / "business-outcomes.csv"
    outcomes = fictional_outcomes(input_data)
    outcome_file.write_bytes(outcomes)
    output = tmp_path / "reconciled"
    report = reconcile(forecast_dir, outcome_file, output)
    assert report["forecast_id"] == forecast["forecast_id"]
    assert report["forecast_timing_status"] == forecast["evaluation_status"]
    assert report["model_capability_status"] == forecast["model_capability_status"]
    assert report["rows"] == 2
    assert report["outcome_source_sha256"] == hashlib.sha256(outcomes).hexdigest()
    assert report["prediction_sha256"] == forecast["prediction_sha256"]
    assert report["prediction_interval_evaluation"]["rows_covered"] <= 2
    assert report["observed_marketing_ranking"]["compared_groups"] == 1
    assert report["observed_paid_rate_contrasts"]["compared_pairs"] == 0
    assert report["observed_paid_rate_contrasts"]["skipped_groups"]["unlabeled"] == 1
    assert (output / "outcomes-original.csv").read_bytes() == outcomes
    assert (output / "predictions.csv").read_bytes() == (forecast_dir / "predictions.csv").read_bytes()
    assert evaluate((output / "predictions.csv").read_bytes(),
                    (output / "aggregate-labels.csv").read_bytes())["metrics"] == report["metrics"]
    assert json.loads((output / "evaluation.json").read_text(encoding="utf-8"))["forecast_sha256"] == report["forecast_sha256"]
    assert (output / "evaluation.sha256").read_text(encoding="ascii").strip() == f"{hashlib.sha256((output / 'evaluation.json').read_bytes()).hexdigest()}  evaluation.json"
    with pytest.raises(ValueError, match="必须为空"):
        reconcile(forecast_dir, outcome_file, output)

    cli_output = tmp_path / "cli-output"
    environment = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    run = subprocess.run([sys.executable, "-m", "marketbench.business_reconcile", str(forecast_dir),
                          str(outcome_file), "--output", str(cli_output)], env=environment,
                         capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(run.stdout)["forecast_id"] == forecast["forecast_id"]
    assert (cli_output / "aggregate-labels.csv").exists()


def test_labeled_paid_rate_contrasts_use_explicit_control_and_report_errors():
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    rows = [row | {"paid_users": 2 + index, "unique_visitors": 20,
                   "data_source": "fictional-followup",
                   "treatment_assignment": "control" if index == 0 else "treatment"}
            for index, row in enumerate(parse_inputs(example.read_bytes()))]
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("id", "probability"))
    for row, probability in zip(rows, (0.2, 0.1)):
        writer.writerow((prediction_row_id(row), probability))
    predictions = output.getvalue().encode()
    report = observed_paid_rate_contrasts(predictions, rows)
    assert report["compared_pairs"] == 1
    assert report["causal_status"] == "randomization_unverified"
    pair = report["comparisons"][0]
    assert (pair["control_variant_id"], pair["treatment_variant_id"]) == ("A", "B")
    assert pair["predicted_absolute_difference_percentage_points"] == pytest.approx(-10)
    assert pair["observed_absolute_difference_percentage_points"] == pytest.approx(5)
    assert pair["observed_difference_95pct_interval_percentage_points"] == pytest.approx(
        [-17.348688617395613, 27.243952699840158])
    assert report["interval_assumption_status"] == "independent_binomial_counts_unverified; pairwise_intervals_unadjusted"
    assert pair["predicted_minus_observed_percentage_points"] == pytest.approx(-15)
    assert report["macro_absolute_error_percentage_points"] == pytest.approx(15)
    assert report["treatment_traffic_weighted_absolute_error_percentage_points"] == pytest.approx(15)
    assert pair["predicted_relative_change"] == pytest.approx(-0.5)
    assert pair["observed_relative_change"] == pytest.approx(0.5)

    rows[0]["paid_users"] = 0
    assert observed_paid_rate_contrasts(predictions, rows)["comparisons"][0]["observed_relative_change"] is None
    rows[0]["treatment_assignment"] = None
    assert observed_paid_rate_contrasts(predictions, rows)["skipped_groups"]["unlabeled"] == 1
    rows[0]["treatment_assignment"] = "treatment"
    assert observed_paid_rate_contrasts(predictions, rows)["skipped_groups"]["invalid_control_or_treatment"] == 1


def test_reconciliation_rejects_changed_forecast_or_unmatched_outcomes(tmp_path):
    model_dir = tmp_path / "model"
    export(synthetic_rows(), "synthetic-sha", "experiment", model_dir, catboost_iterations=10)
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    input_data = example.read_bytes()
    forecast_dir = tmp_path / "forecast"
    predict(input_data, model_dir, "logistic", forecast_dir)
    outcome_file = tmp_path / "business-outcomes.csv"
    original = fictional_outcomes(input_data)
    outcome_file.write_bytes(original)
    forecast_predictions = forecast_dir / "predictions.csv"
    forecast_predictions.write_bytes(forecast_predictions.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="冻结预测与预测清单 SHA-256 不一致"):
        reconcile(forecast_dir, outcome_file, tmp_path / "bad-forecast")

    forecast_predictions.write_bytes(forecast_predictions.read_bytes()[:-7])
    outcome_file.write_bytes(original.replace(b"proposal-v1", b"proposal-v2", 1))
    with pytest.raises(ValueError, match="id 不一致"):
        reconcile(forecast_dir, outcome_file, tmp_path / "bad-outcome")


def test_ai_feature_forecast_reconciliation_keeps_and_verifies_feature_source(tmp_path):
    rows = synthetic_rows()
    llm_columns = {"llm_score": 0.6}
    batch = parse_feature_batch(feature_csv(rows, "llm", llm_columns), "synthetic-sha", rows)
    model_dir = tmp_path / "model"
    export(rows, "synthetic-sha", "experiment", model_dir, catboost_iterations=10,
           ai_feature_batches={"llm": batch})
    example = Path(__file__).resolve().parents[2] / "examples" / "business-prediction-input-example.csv"
    input_data = example.read_bytes()
    features = feature_csv(parse_inputs(input_data), "llm", llm_columns,
                           source=hashlib.sha256(input_data).hexdigest())
    with pytest.raises(ValueError, match="同日时间无法"):
        predict(input_data, model_dir, "logistic_plus_llm", tmp_path / "late-features",
                [features.replace(b"2025-12-01", b"2026-12-05")])
    input_path = tmp_path / "input.csv"
    feature_path = tmp_path / "llm.csv"
    input_path.write_bytes(input_data)
    feature_path.write_bytes(features)
    forecast_dir = tmp_path / "forecast"
    environment = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    subprocess.run([sys.executable, "-m", "marketbench.business_predict", str(input_path),
                    "--model-dir", str(model_dir), "--model", "logistic_plus_llm",
                    "--feature-file", str(feature_path), "--output", str(forecast_dir)],
                   env=environment, capture_output=True, text=True, check=True, timeout=30)
    outcome_file = tmp_path / "outcomes.csv"
    outcome_file.write_bytes(fictional_outcomes(input_data))
    result = reconcile(forecast_dir, outcome_file, tmp_path / "reconciled")
    assert result["rows"] == 2
    assert (tmp_path / "reconciled" / "features-llm.csv").read_bytes() == features
    (forecast_dir / "features-llm.csv").write_bytes(features.replace(b"0.6", b"0.7", 1))
    with pytest.raises(ValueError, match="事前特征文件与预测清单不一致"):
        reconcile(forecast_dir, outcome_file, tmp_path / "tampered")

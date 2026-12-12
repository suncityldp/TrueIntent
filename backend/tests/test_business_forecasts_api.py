import csv
import hashlib
import json
from datetime import date, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi.testclient import TestClient

from trueintent import storage
from trueintent.api import app
from trueintent.business_data import BusinessRow, parse as parse_business_data, prediction_inputs_csv
from trueintent.business_predict import parse_inputs
from trueintent.preregistration import digest as protocol_digest, freeze as freeze_preregistration
from test_business_features import feature_csv
from test_business_training import synthetic_rows
from test_assignment_audit import assignment_log


def test_forecast_workbench_freezes_reconciles_and_verifies_files(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "trueintent.sqlite3")
    rows = synthetic_rows()
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    client = TestClient(app)
    imported = client.post("/api/business-data/imports", files={"file": ("synthetic.csv", output.getvalue().encode())})
    assert imported.status_code == 200, imported.text
    columns = {"ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.4, "ssr_p4": 0.2, "ssr_p5": 0.1}
    training_features = feature_csv(rows, "ssr", columns, source=imported.json()["sha256"])
    trained = client.post("/api/business-models/train",
                          data={"import_sha256": imported.json()["sha256"], "split": "experiment",
                                "prediction_interval_alpha": "0.25"},
                          files={"feature_files": ("ssr.csv", training_features)})
    assert trained.status_code == 200, trained.text
    model_id = trained.json()["id"]
    outcomes = (Path(__file__).resolve().parents[2] / "examples" / "business-assigned-outcome-example.csv").read_bytes()
    input_data = prediction_inputs_csv(parse_business_data(outcomes)["rows"])
    protocol_source = json.loads((Path(__file__).resolve().parents[2] / "examples" /
                                  "preregistration-example.json").read_text(encoding="utf-8"))
    protocol_source["experiment_id"] = "prospective-demo-001"
    protocol_source["prediction_target"] = "aggregate_paid_user_rate"
    protocol_path = tmp_path / "protocol-source.json"
    protocol_path.write_text(json.dumps(protocol_source, ensure_ascii=False), encoding="utf-8")
    frozen_protocol = freeze_preregistration(protocol_path, tmp_path / "protocols").read_bytes()
    mismatched = protocol_source | {"experiment_id": "different-experiment"}
    protocol_path.write_text(json.dumps(mismatched, ensure_ascii=False), encoding="utf-8")
    wrong_protocol = freeze_preregistration(protocol_path, tmp_path / "other-protocols").read_bytes()
    future_record = json.loads(frozen_protocol)
    future_record["frozen_at"] = "2099-01-01T00:00:00+00:00"
    future_record["record_sha256"] = protocol_digest({key: value for key, value in future_record.items() if key != "record_sha256"})
    for invalid_protocol in (wrong_protocol, frozen_protocol + b"changed",
                             json.dumps(future_record, ensure_ascii=False).encode()):
        invalid = client.post("/api/business-forecasts",
                              data={"model_id": model_id, "model_name": "logistic"},
                              files=[("file", ("proposals.csv", input_data)),
                                     ("preregistration", ("invalid.json", invalid_protocol))])
        assert invalid.status_code == 422, invalid.text
    created = client.post("/api/business-forecasts",
                          data={"model_id": model_id, "model_name": "logistic"},
                          files=[("file", ("proposals.csv", input_data)),
                                 ("preregistration", ("prospective-demo-001.json", frozen_protocol))])
    assert created.status_code == 200, created.text
    forecast = created.json()
    forecast_id = forecast["id"]
    assert forecast["forecast"]["catalog_model_id"] == model_id
    assert forecast["forecast"]["input_rows"] == 2
    assert forecast["forecast"]["preregistration"]["record_sha256"] == hashlib.sha256(frozen_protocol).hexdigest()
    assert len(forecast["prediction_preview"]) == 2
    assert client.get("/api/business-forecasts").json()[0]["id"] == forecast_id
    assert client.get(f"/api/business-forecasts/{forecast_id}").json() == forecast
    assert client.get(f"/api/business-forecasts/{forecast_id}/files/input.csv").content == input_data
    assert client.get(f"/api/business-forecasts/{forecast_id}/files/preregistration.json").content == frozen_protocol
    assert client.get(f"/api/business-forecasts/{forecast_id}/files/no.csv").status_code == 404
    assert client.get(f"/api/business-forecasts/{uuid4()}").status_code == 404
    assert client.post("/api/business-forecasts", data={"model_id": model_id, "model_name": "unknown"},
                       files={"file": ("proposals.csv", input_data)}).status_code == 422

    prospective_features = feature_csv(parse_inputs(input_data), "ssr", columns,
                                       source=hashlib.sha256(input_data).hexdigest())
    enhanced = client.post("/api/business-forecasts",
                           data={"model_id": model_id, "model_name": "logistic_plus_ssr"},
                           files=[("file", ("proposals.csv", input_data)),
                                  ("feature_files", ("ssr.csv", prospective_features))])
    assert enhanced.status_code == 200, enhanced.text
    enhanced_id = enhanced.json()["id"]
    assert enhanced.json()["forecast"]["ai_feature_batches"]["ssr"]["sha256"] == hashlib.sha256(prospective_features).hexdigest()
    assert client.get(f"/api/business-forecasts/{enhanced_id}/files/features-ssr.csv").content == prospective_features

    reconciled = client.post(f"/api/business-forecasts/{forecast_id}/reconciliations",
                             files={"file": ("outcomes.csv", outcomes)})
    assert reconciled.status_code == 200, reconciled.text
    item = reconciled.json()
    report = item["report"]
    assert report["forecast_id"] == forecast["forecast"]["forecast_id"]
    assert report["forecast_sha256"] == forecast["forecast_sha256"]
    assert report["preregistration"] == forecast["forecast"]["preregistration"]
    assert report["outcome_source_sha256"] == hashlib.sha256(outcomes).hexdigest()
    assert report["rows"] == 2
    assert report["prediction_interval_evaluation"]["row_coverage"] >= 0
    assert report["observed_marketing_ranking"]["compared_groups"] == 1
    assert report["observed_paid_rate_contrasts"]["compared_pairs"] == 1
    assert report["observed_paid_rate_contrasts"]["comparisons"][0]["control_variant_id"] == "A"
    assert report["observed_funnel_metrics"]["rows"][1]["observed_gmv_minus_refunds"] == "9196.75"
    assert report["observed_assigned_outcome_contrasts"]["comparisons"][0]["observed_gmv_per_assigned_user_difference"] == "35.99"
    assert item["business_import"] is None
    assert client.get("/api/business-reconciliations").json()[0]["id"] == item["id"]
    assert client.get(f"/api/business-reconciliations/{item['id']}").json() == item
    assert client.get(f"/api/business-reconciliations/{item['id']}/files/outcomes-original.csv").content == outcomes
    assert client.get(f"/api/business-reconciliations/{item['id']}/files/preregistration.json").content == frozen_protocol
    assert b"evaluation.json" in client.get(f"/api/business-reconciliations/{item['id']}/files/evaluation.sha256").content
    assert client.get(f"/api/business-reconciliations/{item['id']}/files/no.csv").status_code == 404
    assert client.post(f"/api/business-reconciliations/{uuid4()}/import").status_code == 404

    audit_url = f"/api/business-reconciliations/{item['id']}/assignment-audit"
    assert client.post(f"/api/business-reconciliations/{uuid4()}/assignment-audit",
                       files={"file": ("assignment.csv", b"empty")}).status_code == 404
    assignment_data = assignment_log(parse_business_data(outcomes)["rows"])
    invalid_audit = client.post(audit_url, files={"file": ("assignment.csv", b"invalid")})
    assert invalid_audit.status_code == 422
    attached = client.post(audit_url, files={"file": ("assignment.csv", assignment_data)})
    assert attached.status_code == 200, attached.text
    assert attached.json()["assignment_audit"]["status"] == "counts_match_source_unverified"
    assert attached.json()["assignment_audit"]["outcome_source_sha256"] == report["outcome_source_sha256"]
    assert "assignment-audit.zip" in attached.json()["files"]
    assert client.get(f"/api/business-reconciliations/{item['id']}").json() == attached.json()
    assert client.get(f"/api/business-reconciliations/{item['id']}/files/assignment-audit.zip").status_code == 200
    assert client.post(audit_url, files={"file": ("assignment.csv", assignment_data)}).status_code == 409
    audit_path = tmp_path / "business-reconciliations" / item["id"] / "assignment-audit.zip"
    original_audit_package = audit_path.read_bytes()
    with ZipFile(BytesIO(original_audit_package)) as zipped:
        saved_report = zipped.read("assignment-audit.json")
    changed = BytesIO()
    with ZipFile(changed, "w", ZIP_DEFLATED) as zipped:
        zipped.writestr("assignment-log-original.csv", assignment_data.replace(b"A-0", b"A-tampered", 1))
        zipped.writestr("assignment-audit.json", saved_report)
    audit_path.write_bytes(changed.getvalue())
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    audit_path.write_bytes(original_audit_package)

    report_path = tmp_path / "business-reconciliations" / item["id"] / "evaluation.json"
    checksum_path = report_path.with_suffix(".sha256")
    original_checksum = checksum_path.read_bytes()
    checksum_path.unlink()
    legacy = client.get(f"/api/business-reconciliations/{item['id']}")
    assert legacy.status_code == 200
    assert legacy.json()["integrity_status"] == "legacy_recomputed_no_checksum"
    assert "evaluation.sha256" not in legacy.json()["files"]
    original_report = report_path.read_bytes()
    old_report = json.loads(original_report)
    old_ranking = old_report["observed_net_and_profit_ranking"]
    assert old_ranking.pop("profit_method") == "complete-cost-v2"
    assert old_ranking.pop("profit_breakdown") == []
    for comparison in old_ranking["comparisons"]:
        comparison.pop("cost_basis")
    old_ranking["interpretation"] = "存在 assigned_users 时优先采用随机分配用户分母（ITT）以消除点击选择偏差，同步输出毛支付率遗憾、净支付率（NetCVR）遗憾与每百名分配用户净贡献利润遗憾。"
    report_path.write_text(json.dumps(old_report, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 200
    old_ranking["macro_net_contribution_profit_regret_per_100_users"] = 100
    report_path.write_text(json.dumps(old_report, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    previous_report = json.loads(original_report)
    previous_report.pop("observed_paid_rate_contrasts")
    previous_report.pop("observed_funnel_metrics")
    previous_report.pop("observed_assigned_outcome_contrasts")
    report_path.write_text(json.dumps(previous_report, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 200
    previous_report = json.loads(original_report)
    previous_contrasts = previous_report["observed_paid_rate_contrasts"]
    previous_report.pop("observed_funnel_metrics")
    previous_report.pop("observed_assigned_outcome_contrasts")
    previous_contrasts.pop("interval_method")
    previous_contrasts.pop("interval_assumption_status")
    for pair in previous_contrasts["comparisons"]:
        pair.pop("observed_difference_95pct_interval_percentage_points")
    report_path.write_text(json.dumps(previous_report, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 200
    changed_funnel = json.loads(original_report)
    changed_funnel["observed_funnel_metrics"]["rows"][1]["observed_gmv_minus_refunds"] = "0"
    report_path.write_text(json.dumps(changed_funnel, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    changed_assigned = json.loads(original_report)
    changed_assigned["observed_assigned_outcome_contrasts"]["comparisons"][0]["observed_gmv_per_assigned_user_difference"] = "0"
    report_path.write_text(json.dumps(changed_assigned, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    changed_interval = json.loads(original_report)
    changed_interval["observed_paid_rate_contrasts"]["comparisons"][0]["observed_difference_95pct_interval_percentage_points"][0] = 0
    report_path.write_text(json.dumps(changed_interval, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    report_path.write_bytes(original_report)
    report_path.write_bytes(original_report.replace(b"exploratory_forecast_reconciliation", b"verified_forecast_reconciliation"))
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    report_path.write_bytes(original_report)
    checksum_path.write_bytes(original_checksum)

    imported_outcomes = client.post(f"/api/business-reconciliations/{item['id']}/import")
    assert imported_outcomes.status_code == 200, imported_outcomes.text
    assert imported_outcomes.json()["sha256"] == hashlib.sha256(outcomes).hexdigest()
    assert imported_outcomes.json()["row_count"] == 2
    assert imported_outcomes.json()["already_imported"] is False
    assert client.post(f"/api/business-reconciliations/{item['id']}/import").json()["already_imported"] is True
    assert client.get(f"/api/business-data/imports/{imported_outcomes.json()['sha256']}/raw").content == outcomes
    assert client.get(f"/api/business-reconciliations/{item['id']}").json()["business_import"]["row_count"] == 2

    cost_outcomes = (Path(__file__).resolve().parents[2] / "examples" /
                     "business-assigned-cost-outcome-example.csv").read_bytes()
    with_cost = client.post(f"/api/business-forecasts/{forecast_id}/reconciliations",
                            files={"file": ("cost-outcomes.csv", cost_outcomes)})
    assert with_cost.status_code == 200, with_cost.text
    cost_item = with_cost.json()
    assert cost_item["report"]["observed_funnel_metrics"]["rows"][1]["observed_contribution_profit"] == "3196.75"
    assert cost_item["report"]["observed_assigned_outcome_contrasts"]["comparisons"][0]["observed_contribution_profit_per_assigned_user_difference"] == "13.985"
    assert client.get(f"/api/business-reconciliations/{cost_item['id']}").json() == cost_item
    cost_report_path = tmp_path / "business-reconciliations" / cost_item["id"] / "evaluation.json"
    original_cost_report = cost_report_path.read_bytes()
    cost_report_path.write_bytes(original_cost_report.replace(b"13.985", b"00.000", 1))
    assert client.get(f"/api/business-reconciliations/{cost_item['id']}").status_code == 409
    cost_report_path.write_bytes(original_cost_report)

    protocol_copy = tmp_path / "business-reconciliations" / item["id"] / "preregistration.json"
    protocol_copy.write_bytes(frozen_protocol + b"changed")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    protocol_copy.write_bytes(frozen_protocol)

    prediction_path = tmp_path / "business-forecasts" / forecast_id / "predictions.csv"
    prediction_path.write_bytes(prediction_path.read_bytes() + b"changed")
    assert client.get(f"/api/business-forecasts/{forecast_id}").status_code == 409

    report_path.write_bytes(original_report + b"changed")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    assert client.post(f"/api/business-reconciliations/{item['id']}/import").status_code == 409
    report_path.write_bytes(original_report)
    outcome_path = tmp_path / "business-reconciliations" / item["id"] / "outcomes-original.csv"
    outcome_path.write_bytes(outcomes + b"changed")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409


def test_frozen_ai_features_feed_next_model_with_outcome_lineage(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "trueintent.sqlite3")
    original_rows = synthetic_rows()
    source = StringIO(newline="")
    writer = csv.DictWriter(source, fieldnames=list(BusinessRow.model_fields))
    writer.writeheader()
    writer.writerows([{field: row.get(field) for field in BusinessRow.model_fields} for row in original_rows])
    client = TestClient(app)
    initial_import = client.post("/api/business-data/imports", files={"file": ("historical.csv", source.getvalue().encode())})
    assert initial_import.status_code == 200, initial_import.text
    columns = {"ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.4, "ssr_p4": 0.2, "ssr_p5": 0.1}
    initial_features = feature_csv(original_rows, "ssr", columns, source=initial_import.json()["sha256"])
    initial_model = client.post("/api/business-models/train",
                                data={"import_sha256": initial_import.json()["sha256"], "split": "experiment"},
                                files={"feature_files": ("ssr.csv", initial_features)})
    assert initial_model.status_code == 200, initial_model.text

    future_rows = []
    for row in original_rows:
        future = row.copy()
        future.update(campaign_id=f"next-{row['campaign_id']}",
                      experiment_id=f"next-{row['experiment_id']}", sku_id=f"next-{row['sku_id']}")
        for field in ("available_at", "measurement_start", "measurement_end"):
            future[field] = (date.fromisoformat(row[field]) + timedelta(days=365)).isoformat()
        future_rows.append(future)
    input_data = prediction_inputs_csv(future_rows)
    prospective_features = feature_csv(parse_inputs(input_data), "ssr", columns,
                                       source=hashlib.sha256(input_data).hexdigest())
    forecast = client.post("/api/business-forecasts",
                           data={"model_id": initial_model.json()["id"], "model_name": "logistic_plus_ssr"},
                           files=[("file", ("next-proposals.csv", input_data)),
                                  ("feature_files", ("ssr.csv", prospective_features))])
    assert forecast.status_code == 200, forecast.text
    outcome_file = StringIO(newline="")
    writer = csv.DictWriter(outcome_file, fieldnames=list(BusinessRow.model_fields))
    writer.writeheader()
    writer.writerows([{field: row.get(field) for field in BusinessRow.model_fields} for row in future_rows])
    outcome_data = outcome_file.getvalue().encode()
    reconciled = client.post(f"/api/business-forecasts/{forecast.json()['id']}/reconciliations",
                             files={"file": ("next-outcomes.csv", outcome_data)})
    assert reconciled.status_code == 200, reconciled.text
    reconciliation_id = reconciled.json()["id"]
    imported = client.post(f"/api/business-reconciliations/{reconciliation_id}/import")
    assert imported.status_code == 200, imported.text
    import_sha = imported.json()["sha256"]
    assert client.post("/api/business-models/train", data={"import_sha256": import_sha, "split": "experiment"},
                       files={"feature_files": ("ssr.csv", prospective_features)}).status_code == 422
    assert client.post("/api/business-models/train",
                       data={"import_sha256": initial_import.json()["sha256"], "split": "experiment",
                             "reconciliation_id": reconciliation_id},
                       files={"feature_files": ("ssr.csv", prospective_features)}).status_code == 422
    next_model = client.post("/api/business-models/train",
                             data={"import_sha256": import_sha, "split": "experiment",
                                   "reconciliation_id": reconciliation_id},
                             files={"feature_files": ("ssr.csv", prospective_features)})
    assert next_model.status_code == 200, next_model.text
    feature_manifest = next_model.json()["manifest"]["ai_feature_batches"]["ssr"]
    assert feature_manifest["source_sha256"] == hashlib.sha256(input_data).hexdigest()
    assert feature_manifest["frozen_reconciliation_id"] == reconciliation_id
    assert feature_manifest["forecast_sha256"] == reconciled.json()["report"]["forecast_sha256"]
    assert next_model.json()["manifest"]["source_sha256"] == import_sha
    assert client.get(f"/api/business-models/{next_model.json()['id']}").status_code == 200
    assert client.post("/api/business-models/train",
                       data={"import_sha256": import_sha, "split": "experiment",
                             "reconciliation_id": reconciliation_id},
                       files={"feature_files": ("ssr.csv", prospective_features + b"changed")}).status_code == 422
    frozen_feature = tmp_path / "business-reconciliations" / reconciliation_id / "features-ssr.csv"
    frozen_feature.write_bytes(prospective_features + b"changed")
    assert client.get(f"/api/business-models/{next_model.json()['id']}").status_code == 409
    frozen_feature.unlink()
    assert client.get(f"/api/business-models/{next_model.json()['id']}").status_code == 409

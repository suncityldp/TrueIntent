import csv
import json
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path

from fastapi.testclient import TestClient
import pyarrow as pa
import pyarrow.parquet as pq
from openpyxl import Workbook

from marketbench import storage
from marketbench.api import app
from marketbench.business_data import aggregate_labels_csv, parse, prediction_inputs_csv, prediction_row_id, quality_report
from marketbench.business_predict import parse_inputs


def sample_csv(paid=2):
    rows = [
        {"campaign_id": "case-1", "variant_id": variant, "sku_id": "ac-1", "product_title": "空调", "product_description": "1.5 匹", "marketing_copy": copy, "final_price": "2999", "promotion_rules": "符合资格者享补贴", "service_benefits": "免费送装", "channel": "站内", "traffic_source": "搜索", "material_version": "v1", "available_at": "2026-11-01", "measurement_start": "2026-11-02", "measurement_end": "2026-11-08", "attribution_window": "7 天", "exposure_count": "100", "click_count": "10", "unique_visitors": "20", "paid_users": str(paid), "data_source": "测试导出"}
        for variant, copy in [("A", "价格表达"), ("B", "服务表达")]
    ]
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


def test_business_import_inspect_save_and_read(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "business.sqlite3")
    client = TestClient(app)
    data = sample_csv()
    inspected = client.post("/api/business-data/inspect", files={"file": ("case.csv", data, "text/csv")}).json()
    assert inspected["valid_rows"] == 2
    assert inspected["problems"] == []
    assert inspected["quality"]["groups_with_multiple_variants"] == 1
    assert inspected["quality"]["assigned_rows"] == 0
    imported = client.post("/api/business-data/imports", files={"file": ("case.csv", data, "text/csv")}).json()
    assert imported["row_count"] == 2
    assert not imported["already_imported"]
    assert client.post("/api/business-data/imports", files={"file": ("case.csv", data, "text/csv")}).json()["already_imported"]
    assert len(client.get("/api/business-data/imports").json()) == 1
    stored = client.get(f"/api/business-data/imports/{imported['sha256']}/rows").json()
    assert [row["variant_id"] for row in stored] == ["A", "B"]
    assert stored[0]["marketing_copy"] == "价格表达"
    assert stored[0]["verification_status"] == "user_provided"
    quality = client.get(f"/api/business-data/imports/{imported['sha256']}/quality").json()
    assert quality == inspected["quality"]
    assert quality["row_count_totals"] == {"exposure_count": 200, "click_count": 20, "unique_visitors": 40, "paid_users": 4}
    assert client.get(f"/api/business-data/imports/{imported['sha256']}/raw").content == data
    features_response = client.get(f"/api/business-data/imports/{imported['sha256']}/prediction-inputs.csv")
    labels_response = client.get(f"/api/business-data/imports/{imported['sha256']}/aggregate-labels.csv")
    features = list(csv.DictReader(StringIO(features_response.text)))
    labels = list(csv.DictReader(StringIO(labels_response.text)))
    assert {row["id"] for row in features} == {row["id"] for row in labels}
    assert {"paid_users", "unique_visitors", "click_count", "exposure_count"}.isdisjoint(features[0])
    assert labels_response.headers["x-source-sha256"] == imported["sha256"]
    assert labels_response.headers["x-skipped-zero-visitor-rows"] == "0"
    assert [row["paid_users"] for row in labels] == ["2", "2"]
    assert client.get("/api/business-data/imports/not-found/rows").status_code == 404
    assert client.get("/api/business-data/imports/not-found/quality").status_code == 404
    assert client.get("/api/business-data/imports/not-found/prediction-inputs.csv").status_code == 404


def test_invalid_business_rows_are_not_partially_imported(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "business.sqlite3")
    client = TestClient(app)
    invalid = sample_csv(paid=21)
    parsed = parse(invalid)
    assert parsed["valid_rows"] == 0
    assert len(parsed["problems"]) == 2
    response = client.post("/api/business-data/imports", files={"file": ("bad.csv", invalid, "text/csv")})
    assert response.status_code == 422
    assert client.get("/api/business-data/imports").json() == []


def test_business_import_rejects_late_material_and_duplicate_window():
    original = sample_csv().decode()
    assert len(parse(original.replace("2026-11-01", "2026-11-03").encode())["problems"]) == 2
    lines = original.splitlines()
    duplicate = "\n".join([lines[0], lines[1], lines[1]]) + "\n"
    parsed = parse(duplicate.encode())
    assert parsed["valid_rows"] == 1
    assert parsed["problems"][0]["line"] == 3


def test_business_import_rejects_nonfinite_price():
    data = sample_csv().replace(b"2999", b"Infinity")
    parsed = parse(data)
    assert parsed["valid_rows"] == 0
    assert len(parsed["problems"]) == 2


def test_business_import_accepts_optional_explicit_control_labels():
    rows = list(csv.DictReader(StringIO(sample_csv().decode())))
    rows[0]["treatment_assignment"] = "control"
    rows[1]["treatment_assignment"] = "treatment"
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    parsed = parse(output.getvalue().encode())
    assert parsed["valid_rows"] == 2
    assert parsed["quality"]["treatment_assignment_counts"] == {"control": 1, "treatment": 1}
    assert all("treatment_assignment" not in row for row in
               csv.DictReader(StringIO(prediction_inputs_csv(parsed["rows"]).decode())))
    rows[1]["treatment_assignment"] = "unknown"
    invalid = StringIO(newline="")
    writer = csv.DictWriter(invalid, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    assert parse(invalid.getvalue().encode())["valid_rows"] == 1


def test_business_import_preserves_extended_outcomes_and_reports_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "business.sqlite3")
    client = TestClient(app)
    rows = list(csv.DictReader(StringIO(sample_csv().decode())))
    rows[0].update(unique_exposed_users="80", add_to_cart_users="5", paid_order_count="3",
                   gmv="8997.50", refund_amount="100.25", currency_code="CNY")
    rows[1].update(unique_exposed_users="70", add_to_cart_users="4", paid_order_count="2",
                   gmv="5998.00", refund_amount="0", currency_code="CNY")
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    data = output.getvalue().encode()
    inspected = client.post("/api/business-data/inspect", files={"file": ("extended.csv", data)}).json()
    assert inspected["problems"] == []
    assert inspected["quality"]["optional_outcome_coverage"] == {
        "unique_exposed_users": 2, "add_to_cart_users": 2, "paid_order_count": 2,
        "gmv": 2, "refund_amount": 2, "total_cost": 0,
    }
    assert inspected["quality"]["currency_codes"] == ["CNY"]
    assert inspected["quality"]["complete_optional_outcome_totals"] == {
        "unique_exposed_users": 150, "add_to_cart_users": 9, "paid_order_count": 5,
        "gmv": "14995.50", "refund_amount": "100.25", "total_cost": None,
    }
    imported = client.post("/api/business-data/imports", files={"file": ("extended.csv", data)}).json()
    stored = client.get(f"/api/business-data/imports/{imported['sha256']}/rows").json()
    assert stored[0]["gmv"] == "8997.50"
    assert stored[0]["paid_order_count"] == 3
    assert client.get(f"/api/business-data/imports/{imported['sha256']}/quality").json() == inspected["quality"]
    assert "gmv" not in next(csv.DictReader(StringIO(client.get(
        f"/api/business-data/imports/{imported['sha256']}/prediction-inputs.csv").text)))

    rows[1]["gmv"] = ""
    partial = StringIO(newline="")
    writer = csv.DictWriter(partial, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    quality = parse(partial.getvalue().encode())["quality"]
    assert quality["optional_outcome_coverage"]["gmv"] == 1
    assert quality["complete_optional_outcome_totals"]["gmv"] is None
    rows[1]["gmv"] = "5998.00"
    rows[1]["currency_code"] = "USD"
    mixed = StringIO(newline="")
    writer = csv.DictWriter(mixed, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    mixed_quality = parse(mixed.getvalue().encode())["quality"]
    assert mixed_quality["currency_codes"] == ["CNY", "USD"]
    assert mixed_quality["complete_optional_outcome_totals"]["gmv"] is None


def test_business_import_rejects_inconsistent_extended_counts_and_money():
    rows = list(csv.DictReader(StringIO(sample_csv().decode())))
    cases = [("unique_exposed_users", "101"), ("add_to_cart_users", "21"),
             ("paid_order_count", "1"), ("gmv", "-1"), ("refund_amount", "Infinity")]
    for field, value in cases:
        changed = [row.copy() for row in rows]
        changed[0][field] = value
        changed[0]["currency_code"] = "CNY"
        changed[1][field] = ""
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=list(changed[0]))
        writer.writeheader()
        writer.writerows(changed)
        parsed = parse(output.getvalue().encode())
        assert parsed["valid_rows"] == 1, field
        assert parsed["problems"][0]["line"] == 2, field
    rows[0]["gmv"] = "100.00"
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    assert parse(output.getvalue().encode())["problems"][0]["line"] == 2


def test_extended_outcome_example_matches_frozen_prediction_inputs():
    examples = Path(__file__).resolve().parents[2] / "examples"
    outcome = parse((examples / "business-outcome-extended-example.csv").read_bytes())
    assert outcome["valid_rows"] == 2
    assert outcome["problems"] == []
    assert outcome["quality"]["complete_optional_outcome_totals"]["gmv"] == "15295.00"
    frozen = parse_inputs((examples / "business-prediction-input-example.csv").read_bytes())
    assert [prediction_row_id(row) for row in outcome["rows"]] == [prediction_row_id(row) for row in frozen]


def test_business_prediction_exports_skip_rows_without_denominator():
    rows = parse(sample_csv(paid=0))["rows"]
    rows[0]["unique_visitors"] = 0
    inputs = list(csv.DictReader(StringIO(prediction_inputs_csv(rows).decode())))
    label_bytes, skipped = aggregate_labels_csv(rows)
    labels = list(csv.DictReader(StringIO(label_bytes.decode())))
    assert skipped == 1
    assert len(inputs) == len(labels) == 1
    assert inputs[0]["id"] == labels[0]["id"]
    assert labels[0]["experiment_id"] == rows[1]["experiment_id"]


def test_business_pairs_require_same_experiment_and_measurement_scope():
    rows = list(csv.DictReader(StringIO(sample_csv().decode())))
    rows[0].update(experiment_id="experiment-1", measurement_unit="曝光用户")
    rows[1].update(experiment_id="experiment-2", measurement_unit="曝光用户")
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    separated = parse(output.getvalue().encode())
    assert separated["valid_rows"] == 2
    assert separated["quality"]["experiment_count"] == 2
    assert separated["quality"]["groups_with_multiple_variants"] == 0

    rows[1]["experiment_id"] = "experiment-1"
    rows[1]["attribution_window"] = "14 天"
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    assert parse(output.getvalue().encode())["quality"]["groups_with_multiple_variants"] == 0

    rows[1]["attribution_window"] = "7 天"
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    assert parse(output.getvalue().encode())["quality"]["groups_with_multiple_variants"] == 1


def test_segment_id_separates_rows_and_preserves_legacy_prediction_ids():
    segmented_example = Path(__file__).resolve().parents[2] / "examples" / "business-segmented-outcome-example.csv"
    example = parse(segmented_example.read_bytes())
    assert example["valid_rows"] == 4
    assert example["problems"] == []
    assert example["quality"]["groups_with_multiple_variants"] == 2
    original = parse(sample_csv())["rows"]
    rows = [row | {"segment_id": segment} for segment in ("急需换新", "价格敏感") for row in original]
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    parsed = parse(output.getvalue().encode())
    assert parsed["valid_rows"] == 4
    assert parsed["problems"] == []
    assert parsed["quality"]["segment_count"] == 2
    assert parsed["quality"]["groups_with_multiple_variants"] == 2
    ids = [prediction_row_id(row) for row in parsed["rows"]]
    assert len(set(ids)) == 4
    assert [prediction_row_id(row) for row in original] != ids[:2]
    inputs = prediction_inputs_csv(parsed["rows"])
    assert [prediction_row_id(row) for row in parse_inputs(inputs)] == ids

    legacy = [row.copy() for row in original]
    for row in legacy:
        row.pop("segment_id")
    assert [prediction_row_id(row) for row in legacy] == [prediction_row_id(row) for row in original]
    assert quality_report(legacy)["groups_with_multiple_variants"] == 1
    assert len(parse_inputs(prediction_inputs_csv(legacy))) == 2


def test_business_import_accepts_json_excel_and_parquet(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "business.sqlite3")
    client = TestClient(app)
    records = list(csv.DictReader(StringIO(sample_csv().decode())))
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(list(records[0]))
    for record in records:
        sheet.append(list(record.values()))
    headers = list(records[0])
    for row_number in (2, 3):
        sheet.cell(row_number, headers.index("final_price") + 1, 2999)
        sheet.cell(row_number, headers.index("available_at") + 1, datetime(2026, 11, 1))
        sheet.cell(row_number, headers.index("measurement_start") + 1, datetime(2026, 11, 2))
        sheet.cell(row_number, headers.index("measurement_end") + 1, datetime(2026, 11, 8))
    excel = BytesIO()
    workbook.save(excel)
    parquet = BytesIO()
    pq.write_table(pa.Table.from_pylist(records), parquet)
    cases = [
        ("case.json", json.dumps({"rows": records}, ensure_ascii=False).encode()),
        ("case.xlsx", excel.getvalue()),
        ("case.parquet", parquet.getvalue()),
    ]
    for filename, data in cases:
        inspected = client.post("/api/business-data/inspect", files={"file": (filename, data)}).json()
        assert inspected["valid_rows"] == 2
        assert inspected["problems"] == []
        imported = client.post("/api/business-data/imports", files={"file": (filename, data)}).json()
        assert imported["row_count"] == 2
        assert client.get(f"/api/business-data/imports/{imported['sha256']}/raw").content == data
        assert client.get(f"/api/business-data/imports/{imported['sha256']}/quality").json() == inspected["quality"]
    assert len(client.get("/api/business-data/imports").json()) == 3
    assert client.post("/api/business-data/inspect", files={"file": ("case.txt", sample_csv())}).status_code == 422

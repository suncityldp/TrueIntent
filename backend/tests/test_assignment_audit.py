import csv
import hashlib
from io import StringIO
from pathlib import Path

import pytest

from marketbench.assignment_audit import SCOPE_FIELDS, audit_assignment_counts
from marketbench.business_data import parse as parse_business_data


def example_rows():
    source = (Path(__file__).resolve().parents[2] / "examples" /
              "business-assigned-outcome-example.csv").read_bytes()
    return parse_business_data(source, "outcomes.csv")["rows"]


def assignment_log(rows):
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=[*SCOPE_FIELDS, "unit_id", "assigned_at"])
    writer.writeheader()
    for outcome in rows:
        for number in range(outcome["assigned_users"]):
            writer.writerow({**{field: outcome.get(field, "") for field in SCOPE_FIELDS},
                             "unit_id": f"{outcome['variant_id']}-{number}",
                             "assigned_at": "2026-12-04T12:00:00+08:00"})
    return output.getvalue().encode("utf-8")


def test_assignment_log_counts_and_duplicate_unit():
    rows = example_rows()
    source = assignment_log(rows)
    audit = audit_assignment_counts(source, rows, "outcome-hash")
    assert audit["status"] == "counts_match_source_unverified"
    assert audit["causal_status"] == "randomization_unverified"
    assert audit["matched_unique_units"] == 90
    assert audit["assignment_source_sha256"] == hashlib.sha256(source).hexdigest()
    assert [group["logged_assigned_users"] for group in audit["groups"]] == [40, 50]
    assert not audit["issues"]

    lines = source.decode().splitlines()
    duplicate = ("\n".join([*lines, lines[1]]) + "\n").encode()
    audit = audit_assignment_counts(duplicate, rows, "outcome-hash")
    assert audit["status"] == "inconsistent"
    assert audit["source_rows"] == 91
    assert audit["matched_unique_units"] == 90
    assert audit["issues"][0]["kind"] == "duplicate_or_cross_arm_unit"

    cross_arm = lines[41].replace("B-0", "A-0")
    audit = audit_assignment_counts(("\n".join([*lines[:41], cross_arm, *lines[42:]]) + "\n").encode(),
                                    rows, "outcome-hash")
    assert {issue["kind"] for issue in audit["issues"]} == {
        "duplicate_or_cross_arm_unit", "assignment_count_mismatch"}


def test_assignment_log_rejects_late_or_invalid_input():
    rows = example_rows()
    source = assignment_log(rows).decode()
    late = source.replace("2026-12-04T12:00:00+08:00", "2026-12-06T12:00:00+08:00", 1)
    assert audit_assignment_counts(late.encode(), rows, "outcome-hash")["issues"][0]["kind"] == "assigned_after_measurement_start_date"
    wrong_scope = source.replace("prospective-demo-001", "other-campaign", 1)
    assert {issue["kind"] for issue in audit_assignment_counts(wrong_scope.encode(), rows, "outcome-hash")["issues"]} == {
        "unmatched_assignment_scope", "assignment_count_mismatch"}
    with pytest.raises(ValueError, match="包含时区"):
        audit_assignment_counts(source.replace("+08:00", "", 1).encode(), rows, "outcome-hash")
    with pytest.raises(ValueError, match="同一分配核验口径"):
        audit_assignment_counts(source.encode(), [*rows, rows[0]], "outcome-hash")

"""v0.9.2 G/H fixed-answer regressions. No merchant data or remote models."""

import asyncio
import csv
import hashlib
import io
import json
from copy import deepcopy
from pathlib import Path

import pytest
from trueintent import journey_business as jb
from trueintent import journey_funnel as jf
from trueintent.business_features import parse_prospective_feature_batch

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/journey-v090"


class FixedAnswers:
    def __init__(self, prices, exit_ids=(), retry=False):
        self.prices = prices
        self.messages = []
        self.exit_ids = exit_ids
        self.retry = retry

    async def chat_json_raw(self, system, user, **kwargs):
        message = json.loads(user)
        self.messages.append(message)
        if self.retry:
            self.retry = False
            raise TimeoutError
        i = int(message["消费者"]["id"][1:])
        k = message["当前正在经历的步骤"]["当前步序号"] - 1
        return (
            {
                "step_action": "abandon" if i in self.exit_ids else "continue",
                "perceived_price_now": self.prices[k][i]
                if isinstance(self.prices[0], list)
                else self.prices[i],
                "direct_intent_score": 3,
                "price_basis": "total",
            },
            {},
            False,
        )


def fixture(n=4, disclosed=True, version=3):
    conditions = ["仅限指定地区", "需交旧机"]
    summaries = [
        "到手价2999元，仅限指定地区",
        "详情页，需交旧机" if disclosed else "详情页，产品参数",
    ]
    return {
        "report_schema_version": version,
        "personas": [
            {
                "id": f"p{i:02}",
                "segment": "模拟",
                "need": "空调",
                "weight": 1,
                "budget": 4000,
            }
            for i in range(n)
        ],
        "steps": [
            {
                "step_index": i + 1,
                "step_id": f"s{i + 1}",
                "sku_id": "AC",
                "visible_summary": t,
                "scenario": {
                    "sku_id": "AC",
                    "unit_price": 2999,
                    "conditions": conditions,
                },
                "synthetic_reference_fen": 299900,
            }
            for i, t in enumerate(summaries)
        ],
    }


def run(data, prices=None, client=None):
    return asyncio.run(
        jf.run_journey_funnel(
            jf.JourneyFunnelRequest.model_validate(data),
            client=client or FixedAnswers(prices or [2999] * len(data["personas"])),
            save=False,
        )
    )


def legacy():
    return json.loads((EXAMPLES / "features.json").read_text(encoding="utf-8"))


def test_G01_G02_G03_G07_baseline():
    a = fixture(version=2)
    missing = run(fixture(disclosed=False, version=2))
    x, y = run(a), run(a, [2499, 2499, 3499, 3499])
    assert jb.features(x) == jb.features(y) == jb.features(missing)
    assert x["steps"][0]["mae"] == 0 and y["steps"][0]["mae"] == 500
    assert len(x["findings"]) == 1 and not missing["findings"]
    assert jb.features(x)["paired_coverage"] is None
    p, q = FixedAnswers([2999] * 4), FixedAnswers([2999] * 4)
    run(a, client=p)
    a["personas"][0]["attributes"] = {"会员": "是", "已领店铺券": "是"}
    run(a, client=q)
    assert p.messages == q.messages


def test_H01_H02_baseline():
    for b in legacy():
        row = dict(
            b["plan"],
            measurement_start="2026-12-17",
            measurement_end="2026-12-18",
            available_at="2026-12-16",
            product_title="空调",
            product_description="单台",
            final_price=2999.0,
            channel="jd",
            traffic_source="search",
            attribution_window="7d",
            assignment_unit=None,
        )
        from trueintent.business_data import prediction_inputs_csv, prediction_row_id

        source = hashlib.sha256(
            prediction_inputs_csv([dict(row, unique_visitors=1)])
        ).hexdigest()
        columns = dict(
            id=prediction_row_id(row),
            source_sha256=source,
            feature_family="journey_v2",
            feature_version=b["feature_version"],
            model_id=b["model_id"],
            feature_available_at=b["feature_available_at"],
            simulation_run_id=b["snapshot_id"],
            **b["features"],
        )
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        writer.writerow(columns)
        if row["variant_id"] == "A":
            assert (
                parse_prospective_feature_batch(out.getvalue().encode(), source, [row])[
                    "values"
                ][columns["id"]]["max_adjacent_delta"]
                == 333.33
            )
            assert columns["paired_coverage"] == 1
        else:
            assert (
                columns["max_adjacent_delta"] is None
                and columns["paired_coverage"] is None
            )
            with pytest.raises(ValueError, match="max_adjacent_delta"):
                parse_prospective_feature_batch(out.getvalue().encode(), source, [row])


def test_G01_G02_G03_H04():
    x, y, z = (
        run(fixture()),
        run(fixture(), [2499, 2499, 3499, 3499]),
        run(fixture(disclosed=False)),
    )
    a, b, c = (jb.features(r) for r in [x, y, z])
    assert (
        a["first_signed_gap_fen"]
        == a["first_mae_fen"]
        == a["first_mean_under_fen"]
        == 0
    )
    assert (
        a["first_condition_step"] == 1
        and a["last_condition_step"] == a["complete_disclosure_step"] == 2
    )
    assert a["unseen_condition_count"] == 0 and a["late_condition_count"] == 1
    assert b["first_signed_gap_fen"] == 0 and b["first_mae_fen"] == 50000
    assert (
        b["first_under_share"] == b["first_over_share"] == 0.5
        and b["first_mean_under_fen"] == 25000
    )
    assert y["steps"][0]["distribution"]["conditional_mean_under_fen"] == 50000
    assert c["unseen_condition_count"] == 1 and c["complete_disclosure_step"] is None
    assert z["findings"][0]["code"] == "missing_condition"
    assert "关键条件未见" in z["findings"][0]["fact"]
    data = fixture(disclosed=False)
    data["steps"][0]["coverage"] = "partial"
    assert run(data)["findings"][0]["code"] == "incomplete_coverage"


def test_G04():
    data = fixture(n=2)
    data["personas"][1]["weight"] = 3
    values = jb.features(run(data, [2499, 3499]))
    assert values["first_signed_gap_fen"] == -25000 and values["first_mae_fen"] == 50000
    assert values["first_under_share"] == 0.25
    partial = jb.features(run(data, [2499, None]))
    assert partial["price_unknown_rate"] == 0.75 and partial["first_mae_fen"] == 50000
    missing = jb.features(run(data, [None, None]))
    assert (
        missing["first_mae_fen"] is None
        and missing["verified_share"] == 1
        and missing["first_comparable_share"] == 0
    )


def test_G05_H03_H05():
    for field, value in [("sku_id", "different"), ("unit", "套"), ("quantity", 2)]:
        data = fixture()
        data["steps"][1][field] = value
        result = run(data)
        assert result["features"]["paired_coverage"] is None
        assert result["missing_reasons"]["pair_ess"] == (
            "different_sku" if field == "sku_id" else "different_scope"
        )
        assert not any(
            "decomposition" in row for row in result["steps"][1]["quotes"].values()
        )
    for n, leave, reason in [
        (2, 0, "insufficient_ess"),
        (6, 3, None),
        (7, 4, "low_coverage"),
    ]:
        r = run(fixture(n), client=FixedAnswers([2999] * n, range(leave)))
        assert r["missing_reasons"].get("pair_ess") == reason
        if not reason:
            assert (
                r["features"]["paired_coverage"] == 0.5
                and r["features"]["pair_ess"] == 3
            )
    data = fixture()
    data["personas"][0]["weight"] = 99
    assert run(data)["missing_reasons"]["pair_ess"] == "insufficient_ess"
    for end in (2999, 1999):
        r = run(fixture(), [[2999] * 4, [end] * 4])
        assert (
            r["features"]["max_adjacent_delta_fen"] == 0
            and r["features"]["paired_coverage"] == 1
        )
        assert r["features"]["pair_ess"] == 4
        for row in r["steps"][1]["quotes"].values():
            d = row["decomposition"]
            assert (
                d["delta_t_fen"] + d["correction_fen"]
                == d["delta_p_fen"]
                == (end - 2999) * 100
            )
    data = fixture()
    data["steps"].pop()
    assert run(data)["missing_reasons"]["pair_ess"] == "no_adjacent_step"
    data["steps"][0].pop("synthetic_reference_fen")
    assert run(data)["missing_reasons"]["first_mae_fen"] == "unverified_quote"
    data["steps"][0]["coverage"] = "capture_failed"
    assert run(data)["missing_reasons"]["unseen_condition_count"] == "capture_failed"


def test_G06():
    from trueintent.journey_report import replay

    a = fixture()
    r = run(a, client=FixedAnswers([2999] * 4, [0]))
    assert r["condition_audit"][1]["observed_path"]["p00"] == []
    a["steps"][0].update(revision=2, timestamp_ms=55)
    assert run(a)["snapshot_id"] != r["snapshot_id"]
    assert replay(r)["features"] == r["features"]
    for s in a["steps"]:
        s["scenario"]["conditions"] = []
    assert run(a)["features"]["unseen_condition_count"] == 0


def test_G07_G08_G09(tmp_path, monkeypatch):
    from trueintent import host_judging as host
    from trueintent import journey_report, storage

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "host.sqlite")
    data = fixture(1)
    data["steps"][0]["visible_summary"] = "本款会员领券价2999元"
    data["steps"][1]["visible_summary"] = "下一屏暗号"
    first = FixedAnswers([2999])
    run(data, client=first)
    for attr, canonical in [
        ("会员", "member"),
        ("已领店铺券", "has_coupon"),
        ("是否有旧机", "has_old_device"),
    ]:
        data["personas"][0]["attributes"] = {attr: "是", "另一组": "另一组话术"}
        c = FixedAnswers([2999], retry=True)
        r = run(data, client=c)
        expected = deepcopy(first.messages[0])
        assert expected["消费者"]["attributes"][canonical] is None
        expected["消费者"]["attributes"][canonical] = True
        assert c.messages[0] == c.messages[1] == expected
        assert r["snapshot"]["events"][0]["visible_message"] == expected
    data["steps"][0]["scenario"].update(unit_price=654321)
    data["steps"][0]["synthetic_reference_fen"] = 65432100
    data["steps"][0]["regions"] = [
        {"text": "OCR小字", "role": "条件", "bbox_norm": [0, 0, 0.1, 0.1]}
    ]
    c = FixedAnswers([2999])
    r = run(data, client=c)
    assert (
        c.messages[0] == expected
        and r["features"]["first_signed_gap_fen"] == (654321 - 2999) * 100
    )
    assert not any(
        mark in json.dumps(c.messages[0], ensure_ascii=False)
        for mark in ("654321", "下一屏暗号", "另一组话术", "OCR小字")
    )
    assert (
        journey_report.replay(r)["features"] == r["features"] and len(c.messages) == 2
    )
    data["personas"][0]["attributes"] = {"已领店铺券": "是"}
    data["steps"][0]["scenario"].update(
        rules=[
            {
                "id": "coupon",
                "kind": "trade_in",
                "source_text": "券",
                "amount": 500,
                "eligibility": "ineligible",
            }
        ]
    )
    packet = asyncio.run(
        host.prepare_host_judging(
            host.HostPrepareRequest(scenario="journey_funnel", payload=data)
        )
    )
    task = packet["copy_tasks"][0]
    assert task["prompt"]["消费者"]["attributes"]["has_coupon"] is True
    assert "654321" not in json.dumps(task) and "下一屏暗号" not in json.dumps(
        task, ensure_ascii=False
    )


def test_G10_H03(tmp_path, monkeypatch):
    from trueintent import journey_demo, journey_export, storage

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "demo.sqlite")
    a, b = [journey_demo.draft(v) for v in "AB"]
    for version in [2, 3]:
        req = jf.JourneyCompareRequest(
            journey_a=dict(a, id="A", name="A"),
            journey_b=dict(b, id="B", name="B"),
            personas=a["personas"],
            report_schema_version=version,
        )
        result = asyncio.run(journey_demo.execute(req))
        left, right = result["journey_a"], result["journey_b"]
        assert left["steps"][0]["mae"] == 500 and right["steps"][0]["mae"] == 0
        assert result["comparison"]["leader_id"] is None
        if version == 3:
            assert len(result["comparison"]["condition_changes"]["incomparable"]) == 3
        assert (
            round(result["comparison"]["terminal_completion_diff_b_minus_a_pp"], 2)
            == 16.67
        )
        assert [s["timestamp_ms"] for s in left["steps"]] == [2000, 11000, 23000]
        if version == 2:
            frozen = bind(right, variant="B")
            values, _, method = journey_export.convert(frozen, right)
            assert (
                method == "frozen_v2_events" and values["max_adjacent_delta_fen"] == 0
            )
            assert (
                values["paired_coverage"]
                == right["steps"][1]["vs_previous"]["weighted_coverage"]
            )


def bind(
    report,
    campaign="g0",
    variant="A",
    start="2090-03-01T16:00:00Z",
    end="2090-03-02T16:00:00Z",
):
    plan = jb.Plan(
        campaign_id=campaign,
        experiment_id=campaign,
        variant_id=variant,
        sku_id=report["steps"][0]["sku_id"],
        audience_id="panel",
        measurement_start=start,
        measurement_end=end,
    )
    return jb.bind(report, plan)


def target(b):
    return {
        "binding_id": b["binding_id"],
        "source_ref": "fixture",
        "evidence_at": b["feature_available_at"],
        "product_title": "空调",
        "product_description": "空调一台",
        "final_price_fen": 299900,
        "channel": "jd",
        "traffic_source": "search",
        "attribution_window": "7d",
    }


def exported(bindings, **kwargs):
    from trueintent.journey_export import ExportRequest, export

    return export(
        ExportRequest(
            timezone="Asia/Shanghai", targets=[target(b) for b in bindings], **kwargs
        ),
        bindings,
    )


def test_H01_H02_H04_H06_H07(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from trueintent import api, storage
    from trueintent.business_predict import parse_inputs
    from trueintent.journey_export import ExportRequest, export

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "legacy.sqlite")
    frozen = legacy()
    with TestClient(api.app) as client:
        body = {
            "targets": [target(b) for b in frozen],
            "timezone": "Asia/Shanghai",
            "legacy_bindings": frozen,
        }
        response = client.post("/api/journey/feature-export", json=body)
        assert (
            response.status_code == 200
            and len(response.json()["manifest"]["mapping"]) == 2
        )
        bad = deepcopy(body)
        bad["legacy_bindings"][0]["plan"]["variant_id"] = "wrong"
        assert client.post("/api/journey/feature-export", json=bad).status_code == 422
    old = exported([frozen[0]], feature_family="journey_v2")
    assert old["ready"] and "333.33" in old["features_csv"]
    mapped = exported(frozen)
    assert len(mapped["manifest"]["mapping"]) == 2
    rows = list(csv.DictReader(io.StringIO(mapped["features_csv"])))
    assert rows[0]["max_adjacent_delta_fen"] == "33333.0"
    assert (
        rows[1]["paired_coverage__reason"] == "legacy_unavailable"
        and rows[1]["paired_coverage__missing"] == "1"
    )
    reports = [
        run(fixture()),
        run(fixture(), [2499, 2499, 3499, 3499]),
        run(fixture(disclosed=False)),
    ]
    bindings = [bind(r, variant=str(i)) for i, r in enumerate(reports)]
    altered = deepcopy(reports[0])
    altered["steps"][0]["distribution"]["mae_fen"] = 42
    with pytest.raises(ValueError, match="冻结摘要"):
        bind(altered)
    mapped = exported(bindings)
    inputs = parse_inputs(mapped["inputs_csv"].encode())
    assert (
        inputs[0]["measurement_start"] == inputs[0]["measurement_end"] == "2090-03-02"
    )
    rows = list(csv.DictReader(io.StringIO(mapped["features_csv"])))
    assert [float(x["first_mae_fen"]) for x in rows] == [0, 50000, 0]
    assert [x["complete_disclosure_step"] for x in rows] == ["2", "2", ""]
    b = bindings[0]
    request = ExportRequest(
        timezone="Asia/Shanghai",
        targets=[
            dict(
                target(b),
                product_title="",
                final_price_fen=None,
                evidence_at="2090-04-01T00:00:00Z",
            )
        ],
        preflight_only=True,
    )
    issues = export(request, [b])["issues"]
    assert {i["path"] for i in issues} == {
        "product_title",
        "final_price",
        "evidence_at",
    }
    same_day = deepcopy(b)
    same_day["frozen_at"] = "2090-03-01T16:00:00Z"
    same_day["plan"]["measurement_start"] = "2090-03-01T16:01:00Z"
    same_day["source_sha256"] = jf.digest(same_day["plan"])
    from trueintent.business_data import prediction_row_id

    same_day["id"] = prediction_row_id(same_day["plan"])
    same_day.pop("binding_id")
    same_day["binding_id"] = jf.digest(same_day)
    assert exported([same_day])["issues"][0]["code"] == "same_day"
    with pytest.raises(ValueError):
        exported([dict(b, run_id="tampered")])
    for change in [
        {"simulation_run_id": b["run_id"]},
        {"simulation_run_id": "0" * 64},
        {"source_sha256": "1" * 64},
        {"id": "bad"},
        {"id": rows[1]["id"]},
        {"feature_version": "other"},
        {"refund_amount": "12"},
        {"pair_ess": "NaN"},
        {"first_mae_fen": "Inf"},
        {"verified_share": "1.1"},
        {"first_mae_fen__missing": "1"},
        {"first_mae_fen": "", "first_mae_fen__missing": "1"},
    ]:
        wrong = deepcopy(rows)
        wrong[0].update(change)
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=list(wrong[0]))
        writer.writeheader()
        writer.writerows(wrong)
        with pytest.raises(ValueError):
            parse_prospective_feature_batch(
                out.getvalue().encode(), mapped["manifest"]["source_sha256"], inputs
            )


def test_H08_H09_H10_E2E_4(tmp_path, monkeypatch):
    """40 paired developments, then another group for prospective inference."""
    import math
    import os
    from random import Random

    from fastapi.testclient import TestClient
    from trueintent import api, business_predict, storage
    from trueintent import business_training as bt

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "model.sqlite")
    rng = Random(92)

    def ok(response):
        assert response.status_code == 200, response.text[:1000]
        return response.json()

    def dataset(groups):
        bindings = []
        for g in groups:
            for v in "AB":
                data = fixture(2 if g % 5 == 2 else 4, disclosed=v == "B")
                data["steps"][0]["visible_summary"] += f"（活动 {g}，版本 {v}）"
                if g % 5 == 3:
                    data["steps"][1]["sku_id"] = "AC-other"
                if g % 5 == 4:
                    for s in data["steps"]:
                        s.pop("synthetic_reference_fen")
                r = run(
                    data, [[2499 if v == "A" and g % 5 != 1 else 2999] * 4, [2999] * 4]
                )
                storage.save_journey_eval(r)
                p = jb.Plan(
                    campaign_id=f"case{g}",
                    experiment_id=f"exp{g}",
                    variant_id=v,
                    sku_id="AC",
                    audience_id="panel",
                    measurement_start="2090-03-01T16:00:00Z",
                    measurement_end="2090-03-02T16:00:00Z",
                )
                link = "/api/journey/bind/" + r["id"]
                b = ok(client.post(link, json=p.model_dump(mode="json")))
                assert b == ok(client.post(link, json=p.model_dump(mode="json")))
                bindings.append(b)
        payload = {
            "targets": [
                dict(target(b), channel=["jd", "tmall", "pdd"][i // 2 % 3])
                for i, b in enumerate(bindings)
            ],
            "timezone": "Asia/Shanghai",
        }
        pre = ok(
            client.post(
                "/api/journey/feature-export", json={**payload, "preflight_only": True}
            )
        )
        assert pre["ready"] and "features_csv" not in pre
        bundle = ok(client.post("/api/journey/feature-export", json=payload))
        assert bundle["manifest"] == pre["manifest"]
        rows = business_predict.parse_inputs(bundle["inputs_csv"].encode())
        outcomes = [
            dict(
                r,
                exposure_count=120,
                click_count=110,
                unique_visitors=100,
                paid_users=rng.randrange(10, 40),
                data_source="synthetic",
            )
            for r in rows
        ]
        return bindings, bundle, rows, json.dumps(outcomes, ensure_ascii=False).encode()

    with TestClient(api.app) as client:
        bindings, bundle, rows, outcomes = dataset(range(40))
        imp = ok(
            client.post(
                "/api/business-data/imports", files={"file": ("train.json", outcomes)}
            )
        )
        assert imp["row_count"] == 80
        features = bundle["features_csv"].encode()
        batch = parse_prospective_feature_batch(
            features, bundle["manifest"]["source_sha256"], rows
        )
        first = deepcopy(batch)
        for record in first["values"].values():
            record["pair_ess"] = None
            record["pair_ess__missing"] = 1
        pre = bt._fit_journey_preprocessing(rows[:40], [first])
        assert "pair_ess" in pre["unavailable"] and pre["medians"]["pair_ess"] == 0
        for row in rows[40:]:
            first["values"][jb.prediction_row_id(row)]["pair_ess"] = 1e9
        assert pre == bt._fit_journey_preprocessing(rows[:40], [first])
        train = ok(
            client.post(
                "/api/business-models/train",
                data={
                    "import_sha256": imp["sha256"],
                    "split": "experiment",
                    "calibration": "both",
                    "strategy": "oof_adaptive",
                    "prediction_interval_alpha": "0.1",
                },
                files={"feature_files": ("features.csv", features)},
            )
        )
        manifest = train["manifest"]
        assert (
            manifest["split"]["train_rows"] == 60
            and manifest["split"]["test_rows"] == 20
        )
        assert set(manifest["split"]["train_groups"]).isdisjoint(
            manifest["split"]["test_groups"]
        )
        assert len(manifest["journey_folds"]) == 5
        for fold in manifest["journey_folds"]:
            assert set(fold["training_groups"]).isdisjoint(fold["validation_groups"])
        assert len(manifest["journey_preprocessing"]["columns"]) == 38
        assert (
            ok(client.get("/api/business-models/" + train["id"]))["manifest"]
            == manifest
        )
        # Compare training-time probabilities to a prediction from the persisted model on those same rows.
        from trueintent import business_models

        model = "logistic_plus_journey_v3_platt"
        baseline_file = (
            business_models.model_root() / train["id"] / (model + "-predictions.csv")
        )
        before = {
            r["id"]: float(r["probability"])
            for r in csv.DictReader(io.StringIO(baseline_file.read_text()))
        }
        business_predict.predict(
            bundle["inputs_csv"].encode(),
            baseline_file.parent,
            model,
            tmp_path / "reload",
            [features],
        )
        after = {
            r["id"]: float(r["probability"])
            for r in csv.DictReader(
                io.StringIO((tmp_path / "reload" / "predictions.csv").read_text())
            )
        }
        assert len(before) == 20 and len(after) == 80
        delta = max(abs(v - after[key]) for key, v in before.items())
        assert delta <= 1e-8
        inference, batch2, _prospective, labels = dataset([41])
        model = "logistic_plus_journey_v3_platt"

        def forecast():
            return ok(
                client.post(
                    "/api/business-forecasts",
                    data={"model_id": train["id"], "model_name": model},
                    files={
                        "feature_files": (
                            "features.csv",
                            batch2["features_csv"].encode(),
                        ),
                        "file": ("plan.csv", batch2["inputs_csv"].encode()),
                    },
                )
            )

        p, q = forecast(), forecast()
        assert p["forecast"]["evaluation_status"] == "exploratory_local_lock"
        assert p["forecast"]["input_ids"] == [
            m["prediction_row_id"] for m in batch2["manifest"]["mapping"]
        ]
        diffs = []
        for x, y in zip(p["prediction_preview"], q["prediction_preview"], strict=True):
            a, b = float(x["probability"]), float(y["probability"])
            assert math.isfinite(a) and math.isfinite(b) and abs(a - b) <= 1e-8
            diffs.append(abs(a - b))
        mature = "2090-03-02T16:00:00Z"

        def outcomes_at(time):
            return [
                {
                    "id": b["id"],
                    "binding_id": b["binding_id"],
                    "snapshot_id": b["snapshot_id"],
                    "variant_id": b["plan"]["variant_id"],
                    "observed_at": time,
                    "unique_visitors": 100,
                    "paid_users": row["paid_users"],
                    "refund_or_cancel_users": 0,
                }
                for b, row in zip(inference, json.loads(labels))
            ]

        assert (
            client.post(
                "/api/journey/reconcile", json=outcomes_at("2090-03-01T00:00:00Z")
            ).status_code
            == 422
        )
        assert (
            len(
                ok(client.post("/api/journey/reconcile", json=outcomes_at(mature)))[
                    "rows"
                ]
            )
            == 2
        )
        result = ok(
            client.post(
                "/api/business-forecasts/" + p["id"] + "/reconciliations",
                files={"file": ("labels.json", labels)},
            )
        )
        assert result["report"]["forecast_sha256"] == p["forecast_sha256"]
        key = inference[0]["run_id"]
        original = ok(client.get("/api/journey/" + key))
        assert (
            ok(client.post("/api/journey/replay/" + key, json={}))["features"]
            == original["features"]
        )
        assert ok(client.get("/api/journey/" + key)) == original
        assert (
            "first_mae_fen"
            in client.get("/api/journey/export/" + key + "?format=md").text
        )
        evidence = {
            "groups": 40,
            "rows": 80,
            "train": 60,
            "holdout": 20,
            "folds": 5,
            "legal_missing_rows": sum(bool(b["missing"]) for b in bindings),
            "rejected": 0,
            "missing_rates": bundle["manifest"]["missing_rate"],
            "max_abs_reload_diff": delta,
            "max_abs_repeat_diff": max(diffs),
            "preprocessing": manifest["journey_preprocessing"],
            "forecast_count": len(diffs),
            "paired_results": 2,
            "baseline": train["holdout_evaluations"]["logistic"]["metrics"],
            "augmented": train["holdout_evaluations"]["logistic_plus_journey_v3"][
                "metrics"
            ],
        }
        if os.environ.get("TI_GH_EVIDENCE"):
            Path(os.environ["TI_GH_EVIDENCE"]).write_text(
                json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8"
            )


def test_G08_G09_quoted_reference():
    """A self-reported coupon cannot authorize a discount. The verified scope may differ."""
    data = fixture(1)
    data["personas"][0]["attributes"] = {"已领店铺券": "是"}
    messages = []
    for eligible, expected in [(False, 299900), (True, 249900)]:
        scope = {
            "platform": "jd",
            "shop": "fixture",
            "product_id": "unit",
            "sku_id": "AC",
            "specs": "1.5匹",
            "quantity": 1,
            "region": "bj",
            "channel": "app",
            "eligibility": "已领" if eligible else "未领",
            "service": "标准",
            "period": "2026-01",
        }
        receipt = {
            "source_kind": "verified_checkout",
            "source_ref": "order",
            "scope": scope,
            "evidence_id": "independent",
            "observed_at": "2026-01-12T00:00:00Z",
            "review_state": "confirmed",
            "amount_fen": expected,
        }
        q = {
            "quote_version": 2,
            "currency": "CNY",
            "scope": scope,
            "source_ref": "banner",
            "observed_at": "2026-01-12T01:00:00Z",
            "lines": [
                {
                    "line_id": "L",
                    "sku_id": "AC",
                    "quantity": 1,
                    "unit_promo_fen": 299900,
                }
            ],
            "rules": [
                {
                    "rule_id": "shop",
                    "source_ref": "rules",
                    "kind": "fixed",
                    "applies_to": ["L"],
                    "eligibility": eligible,
                    "amount_fen": 50000,
                }
            ],
            "evidence": [receipt],
        }
        for s in data["steps"]:
            s.pop("synthetic_reference_fen", None)
            s.update(quote_inputs={"p00": q}, specification="1.5匹")
        c = FixedAnswers([2499])
        r = run(data, client=c)
        messages.append(c.messages)
        assert r["features"]["first_signed_gap_fen"] == expected - 249900
        assert r["steps"][0]["quotes"]["p00"]["verification_state"] == "verified"
        assert r["steps"][0]["quotes"]["p00"]["group"] == scope["eligibility"]
        assert c.messages[0]["消费者"]["attributes"]["has_coupon"] is True
        receipt["amount_fen"] += 1
        assert run(data)["features"]["first_mae_fen"] is None
    assert messages[0] == messages[1]


def test_G08_K03_vision(tmp_path, monkeypatch):
    from trueintent import host_judging as host
    from trueintent import journey_demo, storage

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "images.sqlite")
    data = journey_demo.draft("A")
    data["report_schema_version"] = 3
    data["steps"][0].update(visible_summary="独立OCR隐字", text_source="ocr")
    data["provider"] = {
        "base_url": "http://127.0.0.1:8765",
        "chat_model": "fixture",
        "enable_vision": True,
    }
    for mode in ["natural", "assisted"]:
        data["steps"][0]["reading_mode"] = mode
        c = FixedAnswers([2999] * 6)
        result = run(data, client=c)
        assert ("独立OCR隐字" in json.dumps(c.messages[0], ensure_ascii=False)) == (
            mode == "assisted"
        )
        assert result["reading_modes"][mode] == (3 if mode == "natural" else 1)
        packet = asyncio.run(
            host.prepare_host_judging(
                host.HostPrepareRequest(scenario="journey_funnel", payload=data)
            )
        )
        assert (
            "独立OCR隐字" in json.dumps(packet["copy_tasks"], ensure_ascii=False)
        ) == (mode == "assisted")


def test_K04_journey_jobs(tmp_path, monkeypatch):
    import time

    from fastapi.testclient import TestClient
    from trueintent import api, storage

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "jobs.sqlite")
    data = fixture(1)
    data["provider"] = {"base_url": "http://127.0.0.1:8765", "chat_model": "fixture"}
    calls = []

    async def slow(self, *args, **kwargs):
        calls.append(True)
        await asyncio.sleep(0.12)
        return {"step_action": "continue", "perceived_price_now": 2999}, {}, False

    monkeypatch.setattr(jf.ModelClient, "chat_json_raw", slow)
    with TestClient(api.app) as client:
        url = "/api/journey/jobs"
        headers = {"Idempotency-Key": tmp_path.name}
        a = client.post(url, json=data, headers=headers)
        assert a.status_code == 200
        assert a.json() == client.post(url, json=data, headers=headers).json()
        assert (
            client.post(url, json=dict(data, seed=1), headers=headers).status_code
            == 409
        )
        path = url + "/" + a.json()["id"]
        assert client.post(path + "/cancel").status_code == 200
        for _ in range(60):
            state = client.get(path).json()
            if state["state"] != "running":
                break
            time.sleep(0.03)
        assert state["state"] == "cancelled" and len(calls) <= 1
        stored = storage.get_journey_eval(state["result_id"])
        assert stored["execution_status"] == "cancelled"
        with pytest.raises(ValueError, match="未完成"):
            bind(stored)


def test_F06_G09_K03_retired_material(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from trueintent import api, journey_demo, ocr_local, storage
    from trueintent import host_judging as host

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "retired.sqlite")
    data = journey_demo.draft("A")
    data["report_schema_version"] = 3
    first = data["steps"][0]
    material_id = first["material_id"]
    survivor = data["steps"][1]["material_id"]
    first.update(visible_summary="初版隐私标记", text_source="ocr")
    packet = asyncio.run(
        host.prepare_host_judging(
            host.HostPrepareRequest(scenario="journey_funnel", payload=data)
        )
    )
    host_file = Path(packet["tasks"][0]["image_paths"][0])
    assert host_file.is_file()
    data["provider"] = {
        "base_url": "http://127.0.0.1:8765",
        "chat_model": "fixture",
        "enable_vision": True,
    }
    result = run(data, client=FixedAnswers([2999] * 6))
    storage.save_journey_eval(result)
    key = result["id"]
    unrelated = run(fixture())
    storage.save_journey_eval(unrelated)
    with TestClient(api.app) as client:
        plan = {
            "campaign_id": "demo",
            "experiment_id": "exp",
            "variant_id": "A",
            "sku_id": "AC-15",
            "audience_id": "panel",
            "measurement_start": "2090-03-01T16:00:00Z",
            "measurement_end": "2090-03-02T16:00:00Z",
        }
        path = "/api/journey/"
        binding = client.post(path + "bind/" + key, json=plan).json()
        assert "初版隐私标记" in binding["plan"]["marketing_copy"]
        ocr_local.retire(material_id, "deleted")
        assert not host_file.exists()
        assert storage.get_host_judging_packet(packet["packet_id"]) is None
        assert storage.get_material(survivor) is not None
        assert storage.get_journey_eval(unrelated["id"]) == unrelated
        minimal = storage.get_journey_eval(key)
        assert (
            minimal["snapshot_id"] == result["snapshot_id"]
            and "snapshot" not in minimal
        )
        with storage.connect() as db:
            assert not db.execute(
                "SELECT 1 FROM journey_bindings WHERE instr(payload,'初版隐私标记')>0"
            ).fetchall()
        for url in (
            path + key,
            path + "export/" + key,
            path + "export/" + key + "?format=md",
        ):
            assert client.get(url).status_code == 409
        assert client.post(path + "replay/" + key, json={}).status_code == 409
        assert client.post(path + "bind/" + key, json=plan).status_code == 409
        assert (
            client.post(
                path + "feature-export",
                json={"targets": [target(binding)], "timezone": "Asia/Shanghai"},
            ).status_code
            == 409
        )
        with pytest.raises(ValueError, match="stale_material"):
            storage.save_journey_eval(result)

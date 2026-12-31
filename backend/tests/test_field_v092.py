"""Field scoring mechanics only. No real merchant or participant data."""

from copy import deepcopy

import pytest

from scripts import field_v092 as field


def box(sku, y, height):
    return {
        "sku_id": sku,
        "condition_id": "area",
        "frame_id": "first",
        "rect": [1, y, 100, height],
        "condition": {
            "height_px": height,
            "contrast": 4,
            "top": y,
            "viewport_height": 800,
        },
        "benefit": {"height_px": 100, "contrast": 8},
    }


def annotation(item, hidden):
    row = {k: item[k] for k in ("sku_id", "frame_id", "condition_id", "rect")}
    return dict(
        **row,
        independent_id=item["sku_id"] + "-" + str(item["rect"][1]),
        independent=True,
        benefit_text="到手优惠",
        condition_text="指定地区",
        reviews=[
            {"id": identity, "buried": hidden, "viewport": "800", "location": "first"}
            for identity in ("r1", "r2")
        ],
    )


def test_field_requirements_and_reviewers(tmp_path):
    assert field.run(None, tmp_path)["status"] == "blocked"
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf8")
    assert field.run(manifest, tmp_path / "out")["status"] == "blocked"
    assert field.ratio(0, 0)["value"] is None
    sample = box("A", 10, 10)
    auto = field.detect(sample)
    label = annotation(sample, True)
    assert field.compare([auto, auto], [label])["TP"] == 1
    assert field.compare([dict(auto, sku_id="B")], [label])["FN"] == 1
    missing = deepcopy(sample)
    missing["condition"]["contrast"] = None
    assert field.detect(missing)["buried"] is None
    label["reviews"][0]["buried"] = False
    with pytest.raises(KeyError):
        field.adjudicate(label)
    label["adjudication"] = dict(label["reviews"][1], id="third")
    assert field.adjudicate(label) is True


def field_data(root):
    inputs = root / "inputs"
    gold = root / "gold"
    inputs.mkdir()
    gold.mkdir()
    cases = []
    refs = []
    instant = "2026-05-01T12:00:00+08:00"
    for i in range(20):
        key = f"case{i}"
        site = ("jd", "tmall", "douyin", "pdd")[i % 4]
        sku = f"ac{i}"
        scope = {
            "platform": site,
            "shop": "example",
            "product_id": key,
            "sku_id": sku,
            "specs": "A",
            "region": "beijing",
            "channel": "app",
            "eligibility": "regular",
            "service": "standard",
            "quantity": 1,
            "currency": "CNY",
            "period": "2026-05-01",
        }
        common = {"source_ref": key, "applies_to": ["1"], "eligibility": True}
        rules = [
            dict(common, rule_id="a", kind="fixed", amount_fen=10000),
            dict(
                common,
                rule_id="b",
                kind="step",
                step_every_fen=600000,
                amount_fen=10000,
            ),
            dict(
                common,
                rule_id="c",
                kind="rate",
                stage="policy",
                policy="cn-appliance-2026",
                rate_bps=1500,
                cap_fen=150000,
                regions=["beijing"],
                quota_available=True,
            ),
            dict(
                common, rule_id="d", kind="fixed", amount_fen=50000, eligibility=False
            ),
        ]
        flows = [
            {
                "kind": k,
                "order_line_id": "1",
                "event_id": k,
                "amount_fen": 20000,
                "payer": "buyer",
                "payee": "payee",
                "status": "conditional",
                "source_ref": "terms",
            }
            for k in ["asset_income", "card", "service_later"]
        ]
        quote = {
            "quote_version": 2,
            "currency": "CNY",
            "observed_at": instant,
            "source_ref": f"page-{key}",
            "scope": scope,
            "lines": [
                {
                    "line_id": "1",
                    "sku_id": sku,
                    "quantity": 1,
                    "unit_promo_fen": 1200000,
                    "category": "空调",
                    "efficiency": 1,
                }
            ],
            "rules": rules,
            "flows": flows,
        }
        receipt = {
            "source_kind": "verified_checkout",
            "source_ref": "proof-" + key,
            "evidence_id": "proof-" + key,
            "observed_at": instant,
            "scope": scope,
            "price_basis": "pay_now",
            "amount_fen": 1020000,
            "review_state": "confirmed",
        }
        controls = {
            "no_evidence": quote,
            "wrong_sku": dict(
                quote, evidence=[dict(receipt, scope=dict(scope, sku_id="wrong"))]
            ),
            "expired_policy": dict(quote, observed_at="2027-01-01T00:00:00+08:00"),
        }
        frames = [box(sku, 1, 10), box(sku, 80, 30)]
        frame = key.encode()
        proof = b"proof-" + frame
        (inputs / key).write_bytes(frame)
        (gold / key).write_bytes(proof)
        cases.append(
            {
                "case_id": key,
                "activity": key,
                "platform": site,
                "sku_family": sku,
                "creative_family": key,
                "channel": "app",
                "region": "beijing",
                "device": "mobile",
                "adapter_version": "fixture",
                "purpose": "field_acceptance",
                "authorized_scope": "offline",
                "authorized": True,
                "automatic_unedited": True,
                "automatic_version": "fixture",
                "captured_at": instant,
                "timezone": "Asia/Shanghai",
                "member": False,
                "coupon": True,
                "subsidy": True,
                "observed_combinations": [sku],
                "rules_text": "fixture",
                "rules_version": "1",
                "capture": "live",
                "dynamic_change": True,
                "manual_match": True,
                "public_material": key,
                "material_sha256": field.sha(frame),
                "quote": quote,
                "negative_controls": controls,
                "automatic": frames if i >= 2 else frames[1:],
            }
        )
        refs.append(
            {
                "case_id": key,
                "receipt": receipt,
                "checked_fen": 1020000,
                "receipt_file": key,
                "receipt_sha256": field.sha(proof),
                "labels": [annotation(frames[0], True), annotation(frames[1], False)],
                "review_seconds": 5,
                "corrected": frames,
            }
        )
    payload = field.encoded({"cases": cases, "excluded": []})
    (inputs / "cases.json").write_bytes(payload)
    (gold / "labels.json").write_bytes(field.encoded(refs))
    plan = {
        "version": 1,
        "source": "synthetic",
        "locked_cases": [case["case_id"] for case in cases],
        "algorithm": field.VERSION,
        "threshold": 0.12,
        "inputs_sha256": field.sha(payload),
        "frozen_at": instant,
        "unused_holdout": True,
        "development": {"activity": [], "sku_family": [], "creative_family": []},
    }
    return plan, inputs, gold


def test_field_frozen_before_scoring(tmp_path, monkeypatch):
    plan, inputs, gold = field_data(tmp_path)
    output = tmp_path / "private-output"
    reader = field.private_bytes

    def audited(folder, name):
        if folder == gold:
            assert (output / "field-predictions.json").is_file()
        return reader(folder, name)

    monkeypatch.setattr(field, "private_bytes", audited)
    result = field.assess(plan, inputs, gold, output)
    assert result["status"] == "passed", result
    metrics = result["metrics"]
    assert metrics["hits"] == 20 and metrics["false_verifications"] == 0
    assert metrics["automatic"]["recall"]["value"] == 0.9
    assert metrics["automatic"]["TN"] == 20 and metrics["automatic"]["FN"] == 2
    assert metrics["corrected"]["recall"]["value"] == 1
    assert metrics["review_seconds"] == 100
    with pytest.raises(FileExistsError):
        field.assess(plan, inputs, gold, output)
    with pytest.raises(field.Incomplete):
        field.assess(dict(plan, inputs_sha256="bad"), inputs, gold, output)


def test_field_errors_do_not_replace_unknowns(tmp_path):
    plan, inputs, gold = field_data(tmp_path)
    import json

    batch = json.loads((inputs / "cases.json").read_bytes())
    batch["cases"][0]["quote"]["rules"][0]["eligibility"] = None
    batch["cases"][1]["quote"]["evidence"] = [{}]
    batch["cases"][2]["quote"]["lines"][0]["unit_promo_fen"] += 1
    batch["cases"][3]["capture"] = "replay"
    raw = field.encoded(batch)
    (inputs / "cases.json").write_bytes(raw)
    result = field.assess(
        dict(plan, inputs_sha256=field.sha(raw)), inputs, gold, tmp_path / "out"
    )
    metrics = result["metrics"]
    assert result["status"] == "failed"
    assert metrics["hits"] == 17 and metrics["selected"] == 20
    assert (
        metrics["unknown"] == 1
        and metrics["conflicts"] == 1
        and metrics["parse_failures"] == 1
    )
    assert metrics["replay_platforms"] == ["pdd"]

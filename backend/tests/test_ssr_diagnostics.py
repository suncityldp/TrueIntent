import asyncio
import json
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from marketbench.api import app
from marketbench.business_data import parse as parse_business_data, prediction_inputs_csv, prediction_row_id
from marketbench.business_predict import predict
from marketbench.business_training import export, train
from marketbench.models import ExperimentInput, Product, Provider
from marketbench.preregistration import evaluate_verdict, freeze
from marketbench.presets import classify_models, probe_endpoint, suggest_embedding_prefix
from marketbench.ssr import anchor_sets_for, diagnose_anchors, diagnose_ssr_run, score
from marketbench.ssr_diagnostics import (
    DEFAULT_CORPUS,
    audit_all_controls,
    benchmark_embedding,
    evaluate_scored_corpus,
    load_corpus,
    score_direct_likert,
)
from marketbench.variant_generation import audit_draft_facts
from test_business_features import feature_csv
from test_business_training import synthetic_rows


def test_ssr_v2_anchors_and_healthy_vs_collapsed_diagnostics():
    assert len(anchor_sets_for("zh-v0.1")) == 2
    assert len(anchor_sets_for("zh-v0.2")) == 4
    with pytest.raises(ValueError, match="不支持"):
        anchor_sets_for("zh-v99")

    # Well-separated ordinal geometry on a semicircle: L1..L5 spread from 180 deg to 0 deg.
    angles = np.linspace(np.pi, 0.0, 5)
    healthy_anchors = [[[float(np.cos(a)), float(np.sin(a))] for a in angles] for _ in range(2)]
    healthy_diag = diagnose_anchors(healthy_anchors)
    assert healthy_diag["status"] == "healthy"
    assert healthy_diag["health_flags"] == []
    assert healthy_diag["ordinal_monotonicity_rate"] == 1.0
    assert healthy_diag["max_polar_cosine_l1_l5"] < 0

    responses = [[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0]]
    run_diag = diagnose_ssr_run(responses, healthy_anchors)
    assert run_diag["status"] == "healthy"
    assert run_diag["mean_similarity_spread"] > 0.4
    assert run_diag["mean_anchor_set_disagreement"] == 0.0

    scored = score([1.0, 0.0], healthy_anchors, anchor_set_version="zh-v0.2")
    assert scored["anchor_set_version"] == "zh-v0.2"
    assert scored["ssr_algorithm_version"] == "official-min-subtract-zh-v0.2"

    # Collapsed embedding space (all anchors nearly identical, like Nomic on Chinese).
    collapsed_anchors = [
        [[1.0, 0.00], [1.0, 0.02], [1.0, 0.01], [1.0, 0.03], [1.0, 0.005]],
        [[1.0, 0.00], [1.0, -0.02], [1.0, 0.01], [1.0, -0.01], [1.0, 0.005]],
    ]
    collapsed_diag = diagnose_ssr_run([[1.0, 0.01], [1.0, -0.01]], collapsed_anchors)
    assert collapsed_diag["status"] == "degraded_embedding_separation"
    assert "collapsed_anchor_polarity" in collapsed_diag["health_flags"]
    assert "narrow_similarity_spread" in collapsed_diag["health_flags"]


def test_zh_diagnostic_corpus_structure_and_scoring_metrics():
    corpus = load_corpus(DEFAULT_CORPUS)
    assert len(corpus["items"]) == 60
    assert len(corpus["categories"]) == 9
    assert all(any(item["category"] == cat for item in corpus["items"]) for cat in corpus["categories"])

    perfect_scores = {item["id"]: float(item["expected_level"]) for item in corpus["items"]}
    metrics = evaluate_scored_corpus(corpus, perfect_scores)
    assert metrics["spearman_rho"] == pytest.approx(1.0)
    assert metrics["mae"] == 0.0
    assert metrics["within_acceptable_range_rate"] == 1.0
    assert metrics["contrastive_pass_count"] == metrics["contrastive_total"]


def test_benchmark_embedding_and_direct_likert_with_mock_transport(tmp_path):
    corpus = load_corpus(DEFAULT_CORPUS)
    small_corpus = {**corpus, "items": corpus["items"][:10]}
    small_corpus["categories"] = sorted({item["category"] for item in small_corpus["items"]})
    small_corpus["contrastive_expectations"] = [
        pair for pair in corpus["contrastive_expectations"]
        if pair["higher"] in small_corpus["categories"] and pair["lower"] in small_corpus["categories"]
    ]
    corpus_path = tmp_path / "small.json"
    corpus_path.write_text(json.dumps(small_corpus, ensure_ascii=False), encoding="utf-8")

    angles = np.linspace(np.pi, 0.0, 5)
    anchor_vecs = [[float(np.cos(a)), float(np.sin(a))] for a in angles]
    text_to_level = {item["text"]: item["expected_level"] for item in small_corpus["items"]}

    def transport(request):
        body = json.loads(request.content)
        if request.url.path.endswith("/embeddings"):
            vecs = []
            for idx, text in enumerate(body["input"]):
                if text in text_to_level:
                    lvl = text_to_level[text] - 1
                    vecs.append({"index": idx, "embedding": anchor_vecs[lvl]})
                else:
                    # Anchor vectors cycle 0..4
                    anchor_idx = (idx - len(small_corpus["items"])) % 5
                    vecs.append({"index": idx, "embedding": anchor_vecs[anchor_idx]})
            return httpx.Response(200, json={"data": vecs})
        user_text = body["messages"][1]["content"]
        lvl = text_to_level[user_text]
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps({"level": lvl, "reason": "ok"})}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        })

    provider = Provider(base_url="http://mock.local/v1", chat_model="mock-chat", embedding_model="mock-embed")

    async def run_both():
        from marketbench.provider import ModelClient
        mc = ModelClient(provider)
        await mc.client.aclose()
        mc.client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        try:
            emb_res = await benchmark_embedding(provider, "zh-v0.2", corpus_path, client=mc)
            dir_res = await score_direct_likert(provider, corpus_path, http_client=mc.client)
            return emb_res, dir_res
        finally:
            await mc.client.aclose()

    emb_res, dir_res = asyncio.run(run_both())
    assert emb_res["ssr_diagnostics"]["status"] == "healthy"
    assert emb_res["metrics"]["spearman_rho"] > 0.95
    assert dir_res["metrics"]["mae"] == 0.0
    assert dir_res["usage"]["calls"] == 10


def test_audit_controls_on_saved_logs_if_present():
    price_log = Path(__file__).resolve().parents[2] / "data" / "controls" / "price-sensitivity-runs.jsonl"
    if not price_log.exists():
        pytest.skip("Control logs not present")
    report = audit_all_controls()
    assert report["aggregate_summary"]["mean_polar_cosine_l1_l5"] > 0.9
    assert "collapsed_anchor_polarity" in report["aggregate_summary"]["health_flags"]
    assert report["controls"]["price_sensitivity"]["price_budget_boundary_audit"]["personas_crossing_budget"] == 0


def test_draft_fact_audit_flags_price_undercut_and_unverified_claims():
    product = Product(title="空调", brand="示范", description="1.5 匹一级能效", final_price=2999, benefits="免费送装")
    clean = audit_draft_facts(product, "1.5 匹一级能效空调，到手价 2999 元，享免费送装。")
    assert clean["status"] == "passed"
    assert clean["warnings"] == []

    bad = audit_draft_facts(product, "全员享国补立减500元，到手价 2499 元，送十年质保和赠品！")
    assert bad["status"] == "needs_review"
    assert any("2499" in w for w in bad["warnings"])
    assert any("国补" in w for w in bad["warnings"])
    assert any("质保" in w for w in bad["warnings"])


def test_extended_business_fields_catboost_ai_and_calibration(tmp_path):
    rows = synthetic_rows()
    for index, row in enumerate(rows):
        row["brand"] = "品牌A" if index % 2 == 0 else "品牌B"
        row["category"] = "空调"
        row["list_price"] = row["final_price"] + 500.0
        row["competitor_context"] = "竞品售价高 200 元"
    # Verify v3 row id differs from legacy when extended fields present
    v3_id = prediction_row_id(rows[0])
    plain = {k: v for k, v in rows[0].items() if k not in ("brand", "category", "list_price", "competitor_context")}
    assert v3_id != prediction_row_id(plain)

    ssr_cols = {"ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.3, "ssr_p4": 0.25, "ssr_p5": 0.15}
    from marketbench.business_features import parse_feature_batch
    ssr_csv = feature_csv(rows, "ssr", ssr_cols, source="ext-sha")
    batch = parse_feature_batch(ssr_csv, "ext-sha", rows)

    model_dir = tmp_path / "model"
    manifest = export(rows, "ext-sha", "experiment", model_dir, catboost_iterations=10,
                      calibration="both", ai_feature_batches={"ssr": batch})
    assert manifest["feature_version"] == "business-basic-v3"
    assert "catboost_plus_ssr" in manifest["prediction_sha256"]
    assert "logistic_plus_ssr_platt" in manifest["prediction_sha256"]
    assert "catboost_plus_ssr_isotonic" in manifest["prediction_sha256"]

    # Prospective prediction using extended inputs + catboost_plus_ssr_platt
    subset = rows[:2]
    input_bytes = prediction_inputs_csv(subset)
    import hashlib
    sub_ssr = feature_csv(subset, "ssr", ssr_cols, source=hashlib.sha256(input_bytes).hexdigest())
    forecast = predict(input_bytes, model_dir, "catboost_plus_ssr_platt", tmp_path / "forecast", [sub_ssr])
    assert forecast["feature_version"] == "business-basic-v3"
    assert forecast["calibration_version"] == "logit-binomial-v1"


def test_preregistration_verdict_rules(tmp_path):
    protocol = json.loads((Path(__file__).resolve().parents[2] / "examples" / "preregistration-example.json").read_text(encoding="utf-8"))
    protocol["protocol_intent"] = "formal"
    protocol["experiment_id"] = "formal-test-001"
    protocol["minimum_meaningful_effect"] = 0.01
    protocol["required_sample_size"] = 100
    src = tmp_path / "src.json"
    src.write_text(json.dumps(protocol, ensure_ascii=False), encoding="utf-8")
    frozen = json.loads(freeze(src, tmp_path / "out").read_text(encoding="utf-8"))

    # Interval exceeds delta but external timing unverified -> BLOCKED
    blocked = evaluate_verdict(frozen, [0.02, 0.05], observed_sample_size=120, external_timing_verified=False)
    assert blocked["verdict"] == "BLOCKED"
    # Verified -> PASS
    passed = evaluate_verdict(frozen, [0.02, 0.05], observed_sample_size=120, external_timing_verified=True)
    assert passed["verdict"] == "PASS"
    # Upper <= delta -> FAIL
    failed = evaluate_verdict(frozen, [-0.01, 0.01], observed_sample_size=120, external_timing_verified=True)
    assert failed["verdict"] == "FAIL"
    # Spans delta -> INCONCLUSIVE
    inconclusive = evaluate_verdict(frozen, [0.005, 0.02], observed_sample_size=120, external_timing_verified=True)
    assert inconclusive["verdict"] == "INCONCLUSIVE"
    # Sample size too small -> INCONCLUSIVE
    underpowered = evaluate_verdict(frozen, [0.02, 0.05], observed_sample_size=50, external_timing_verified=True)
    assert underpowered["verdict"] == "INCONCLUSIVE"


def test_presets_and_provider_discovery_api():
    assert classify_models(["qwen3-27b", "bge-m3", "nomic-embed-text-v1.5"]) == (
        ["qwen3-27b"], ["bge-m3", "nomic-embed-text-v1.5"]
    )
    assert suggest_embedding_prefix("nomic-embed-text-v1.5") == "classification: "
    assert suggest_embedding_prefix("bge-m3") == ""

    def transport(request):
        return httpx.Response(200, json={"data": [{"id": "qwen3-14b"}, {"id": "bge-m3"}]})

    async def probe():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as c:
            return await probe_endpoint("Mock", "http://127.0.0.1:1234/v1", client=c)

    probed = asyncio.run(probe())
    assert probed["reachable"] is True
    assert probed["suggested_chat_model"] == "qwen3-14b"
    assert probed["suggested_embedding_model"] == "bge-m3"
    assert probed["embedding_warning"] == ""

    client = TestClient(app)
    res = client.get("/api/presets")
    assert res.status_code == 200
    body = res.json()
    assert len(body["experiments"]) >= 3
    assert len(body["audiences"]) >= 4
    strat24 = next(a for a in body["audiences"] if a["id"] == "appliance-stratified-24")
    assert len(strat24["personas"]) == 24
    assert len({p["id"] for p in strat24["personas"]}) == 24
    assert len({p["segment"] for p in strat24["personas"]}) == 6
    assert all("city_tier" in p.get("attributes", {}) for p in strat24["personas"])
    # Verify 100-persona upper bound passes and 101 fails validation
    from marketbench.models import ExperimentInput
    from marketbench.sampling import SamplingRequest
    import pytest
    base_personas = [
        {"id": f"p{i}", "segment": "刚需", "need": "换新", "budget": 3000, "concern": "安装", "weight": 1.0}
        for i in range(100)
    ]
    assert SamplingRequest(personas=base_personas, count=100, seed=1).count == 100
    with pytest.raises(Exception):
        SamplingRequest(personas=base_personas, count=101, seed=1)
    assert ExperimentInput(
        product=body["experiments"][0]["product"],
        variants=body["experiments"][0]["variants"],
        personas=base_personas,
        provider={"base_url": "http://127.0.0.1:1235/v1", "chat_model": "c", "embedding_model": "e"},
    ).personas.__len__() == 100
    assert client.get("/api/research/ssr-root-cause-audit").status_code == 200

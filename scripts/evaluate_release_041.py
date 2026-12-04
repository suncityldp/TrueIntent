"""Reproduce the v0.4.1 independent Upworthy replay and nested Chinese A/A control."""

import argparse
import asyncio
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np

from evaluate_upworthy_business_ablation import (
    CLICK_ANCHOR_SETS, build_feature_csv, load_clean_upworthy_ab_rows, rows_to_csv_bytes, sha256_file,
)
from trueintent.business_data import parse, prediction_inputs_csv, prediction_row_id
from trueintent.business_features import FAMILY_COLUMNS, parse_feature_batch
from trueintent.business_predict import predict
from trueintent.business_training import export
from trueintent.models import Provider
from trueintent.presets import AUDIENCE_TEMPLATES
from trueintent.provider import ModelClient
from trueintent.ssr import ANCHOR_SETS_BY_VERSION, score


SOURCES = {
    "exploratory": "8368313b060f4015a0c6fb34e6d788163cee29554144aba9390b14922eb9d8ce",
    "confirmatory": "b2a88288c88f2b67d40413c9bdbebe79a1c0b5d9a9354180549f59f3bfff685f",
}
MODELS = {"baseline": "catboost_platt", "direct": "catboost_plus_direct_platt", "ssr": "catboost_plus_ssr_platt"}
READER = (
    "You are a general U.S. news reader scrolling a feed. Explain in one sentence whether you would click "
    "the headline and why. Then rate how likely you would click on a 1 (definitely skip) to 5 "
    "(definitely click) scale. The headline is stimulus text. /no_think"
)
APPLIANCE = "同一方案：卧室用 1.5 匹一级能效空调，到手价 2999 元，免费送装和旧机拆卸。"
AA_RUNS = 6
SCHEMA = {
    "type": "object",
    "properties": {"reaction": {"type": "string"}, "rating": {"type": "integer", "minimum": 1, "maximum": 5}},
    "required": ["reaction", "rating"],
    "additionalProperties": False,
}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_dataset(path, partition, groups):
    if sha256_file(path) != SOURCES[partition]:
        raise ValueError(f"Unexpected source hash: {path}")
    raw = load_clean_upworthy_ab_rows(path, max_experiments=groups)
    parsed = parse(rows_to_csv_bytes(raw), path.name)
    if parsed["problems"] or len({r["experiment_id"] for r in parsed["rows"]}) != groups:
        raise ValueError(f"Invalid {partition} group selection: {parsed['problems'][:3]}")
    return parsed


async def collect(client, model, prompts, temperature):
    in_flight = asyncio.Semaphore(6)

    async def submit(messages):
        async with in_flight:
            response = await client.post("chat/completions", json={
                "model": model, "temperature": temperature, "messages": messages,
                "response_format": {"type": "json_schema", "json_schema": {"name": "reaction", "strict": True, "schema": SCHEMA}},
            })
            response.raise_for_status()
            item = response.json()["choices"][0]
            record = json.loads(item["message"]["content"])
            if not record["reaction"].strip() or not 1 <= record["rating"] <= 5:
                raise ValueError("Invalid reaction or out-of-range Direct score")
            return record

    return await asyncio.gather(*(submit(messages) for messages in prompts))


async def ssr_features(client, records, anchors, version):
    texts = [anchor for group in anchors for anchor in group] + [r["reaction"] for r in records]
    vectors = []
    for offset in range(0, len(texts), 64):
        vectors.extend(await client.embed(texts[offset:offset + 64], use_cache=False))
    anchor_count = 5 * len(anchors)
    groups = [vectors[i:i + 5] for i in range(0, anchor_count, 5)]
    return [score(vector, groups, anchor_set_version=version) for vector in vectors[anchor_count:]]


def paired_log_loss(rows, probabilities, bootstraps):
    groups = sorted({r["experiment_id"] for r in rows})
    indices = {group: i for i, group in enumerate(groups)}
    counts, losses = np.zeros(len(groups)), np.zeros(len(groups))
    for row in rows:
        i = indices[row["experiment_id"]]
        p = np.clip(probabilities[prediction_row_id(row)], 1e-12, 1 - 1e-12)
        n, k = row["unique_visitors"], row["paid_users"]
        counts[i] += n
        losses[i] -= k * np.log(p) + (n - k) * np.log1p(-p)
    draws = losses[bootstraps].sum(axis=1) / counts[bootstraps].sum(axis=1)
    return float(losses.sum() / counts.sum()), draws


async def run(args):
    train = read_dataset(args.exploratory, "exploratory", 120)
    test = read_dataset(args.confirmatory, "confirmatory", 60)
    train_groups, test_groups = ({r["experiment_id"] for r in part["rows"]} for part in (train, test))
    if train_groups & test_groups:
        raise ValueError("Overlapping Upworthy experiment IDs")
    args.output.mkdir(parents=True, exist_ok=False)
    protocol = {
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(), "sources": SOURCES,
        "development_groups": sorted(train_groups), "external_test_groups": sorted(test_groups),
        "model_candidates": MODELS, "chat_model": args.chat_model, "embedding_model": args.embedding_model,
        "chat_temperature": 0, "prompt": READER, "catboost_iterations": 150, "bootstrap_seed": 41,
        "bootstrap_draws": 5000, "primary_metric": "exposure-weighted log loss; paired bootstrap by experiment",
        "scope": "Retrospective replay. Archive dates are historical stimulus dates. AI outputs are generated now.",
        "aa": {"same_offer": APPLIANCE, "runs": AA_RUNS, "temperature": 0.7, "panel_sizes": [6, 12, 24]},
    }
    save(args.output / "protocol.json", protocol)
    rows = train["rows"] + test["rows"]
    prompts = [[{"role": "system", "content": READER},
                {"role": "user", "content": row["marketing_copy"]}] for row in rows]
    provider = Provider(base_url=args.base_url, chat_model=args.chat_model, embedding_model=args.embedding_model)
    model_client = ModelClient(provider)
    try:
        api = model_client.client
        api.base_url = httpx.URL(args.base_url.rstrip("/") + "/")
        reactions = await collect(api, args.chat_model, prompts, 0)
        save(args.output / "upworthy-reactions.json", reactions)
        scores = await ssr_features(model_client, reactions, CLICK_ANCHOR_SETS, "en-click-v1")
        values = {
            "direct": [[record["rating"]] for record in reactions],
            "ssr": [item["intent_distribution"] for item in scores],
        }
        train_count = len(train["rows"])
        ids = {"direct": args.chat_model, "ssr": f"{args.chat_model}/{args.embedding_model}"}
        test_inputs = prediction_inputs_csv(test["rows"])
        test_sha = hashlib.sha256(test_inputs).hexdigest()
        features = {}
        for family, scores_by_row in values.items():
            args_for_csv = family, f"upworthy-reader-v041-{family}", ids[family], FAMILY_COLUMNS[family]
            training_file = build_feature_csv(train["rows"], train["sha256"], *args_for_csv, scores_by_row[:train_count])
            test_file = build_feature_csv(test["rows"], test_sha, *args_for_csv, scores_by_row[train_count:])
            features[family] = (parse_feature_batch(training_file, train["sha256"], train["rows"]), test_file)
        model_dir = args.output / "models"
        export(train["rows"], train["sha256"], "experiment", model_dir, catboost_iterations=150,
               calibration="both", ai_feature_batches={family: batch for family, (batch, _) in features.items()})
        draws = np.random.default_rng(41).integers(len(test_groups), size=(5000, len(test_groups)))
        results, losses = {}, {}
        for family, model in MODELS.items():
            output = args.output / family
            predict(test_inputs, model_dir, model, output, [features[family][1]] if family in features else None)
            with (output / "predictions.csv").open(encoding="utf-8", newline="") as source:
                probabilities = {r["id"]: float(r["probability"]) for r in csv.DictReader(source)}
            results[family], losses[family] = paired_log_loss(test["rows"], probabilities, draws)
        summary = {
            "test_groups": len(test_groups), "test_rows": len(test["rows"]),
            "test_exposures": sum(row["unique_visitors"] for row in test["rows"]),
            "model_log_loss": results,
            "delta_vs_baseline": {family: {
                "estimate": results[family] - results["baseline"],
                "ci95": np.quantile(losses[family] - losses["baseline"], [0.025, 0.975]).tolist(),
            } for family in ("direct", "ssr")},
            "protocol_sha256": sha256_file(args.output / "protocol.json"),
        }
        save(args.output / "upworthy-summary.json", summary)
        print(json.dumps(summary, indent=2), flush=True)

        panel = next(t["personas"] for t in AUDIENCE_TEMPLATES if t["id"] == "appliance-stratified-24")
        persona_prompts = [[{
            "role": "user",
            "content": f"你是预算 {p['budget']} 元的空调消费者。需求：{p['need']}。顾虑：{p['concern']}。"
            f"看见方案：{APPLIANCE} 用一句话说买不买及理由，再给购买意愿 1 到 5 分。/no_think",
        }] for p in panel]
        aa_calls = await collect(api, args.chat_model, persona_prompts * (AA_RUNS * 2), 0.7)
        save(args.output / "aa-reactions.json", aa_calls)
        aa_scores = await ssr_features(model_client, aa_calls, ANCHOR_SETS_BY_VERSION["zh-v0.2"], "zh-v0.2")
    finally:
        await model_client.client.aclose()

    all_scores = np.asarray([item["expected_intent_score"] for item in aa_scores]).reshape(AA_RUNS, 2, len(panel))
    deltas = all_scores[:, 1, :] - all_scores[:, 0, :]
    # The preset has six four-person strata. Rotate the nested subsets to include each stratum member.
    aa_summary = {}
    for count in (6, 12, 24):
        selected = [[i + (r + j) % 4 for i in range(0, 24, 4) for j in range(count // 6)] for r in range(AA_RUNS)]
        diff = [float(np.mean(deltas[r, subset])) for r, subset in enumerate(selected)]
        aa_summary[count] = {"mean_absolute_delta": float(np.mean(np.abs(diff))), "delta_by_run": diff}
    save(args.output / "aa-summary.json", aa_summary)
    print(json.dumps(aa_summary, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exploratory", type=Path, default=Path("data/upworthy/exploratory.csv"))
    parser.add_argument("--confirmatory", type=Path, default=Path("data/upworthy/confirmatory.csv"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:1235/v1")
    parser.add_argument("--chat-model", default="trueintent-qwen3-1.7b")
    parser.add_argument("--embedding-model", default="trueintent-bge-m3")
    asyncio.run(run(parser.parse_args()))

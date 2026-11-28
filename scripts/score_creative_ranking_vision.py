"""Score the frozen image-only probe against observational CreativeRanking CTRs."""

import hashlib
import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "reports/creative-ranking-test-sample-v1.json"
PROTOCOL = ROOT / "reports/creative-ranking-vision-protocol-v1.json"
CALLS = ROOT / "data/creative-ranking/vision-calls-v1.jsonl"
REPORT = ROOT / "reports/creative-ranking-vision-v1.json"


def parse_ranking(content: str) -> list[str]:
    value = content.strip()
    if value.startswith("```"):
        value = value.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    ranking = json.loads(value)["ranking"]
    if not isinstance(ranking, list) or len(ranking) != 3 or set(ranking) != set("ABC"):
        raise ValueError(f"Invalid model ranking: {content!r}")
    return ranking


def main() -> None:
    manifest_bytes = MANIFEST.read_bytes()
    protocol_bytes = PROTOCOL.read_bytes()
    calls_bytes = CALLS.read_bytes()
    manifest = json.loads(manifest_bytes)
    protocol = json.loads(protocol_bytes)
    if hashlib.sha256(manifest_bytes).hexdigest() != protocol["source_manifest_sha256"]:
        raise ValueError("Manifest changed after protocol freeze")
    protocol_hash = hashlib.sha256(protocol_bytes).hexdigest()
    calls = [json.loads(line) for line in calls_bytes.splitlines()]
    by_item = {record["item_id"]: record for record in calls}
    if len(calls) != len(by_item) or len(calls) != protocol["planned_calls"]:
        raise ValueError(f"Expected {protocol['planned_calls']} unique model calls, found {len(calls)}")
    if any(record["protocol_sha256"] != protocol_hash for record in calls):
        raise ValueError("Model call protocol hash mismatch")
    if any(record["raw_response"]["model"] != protocol["model"] or
           record["raw_response"]["choices"][0]["finish_reason"] != "stop" for record in calls):
        raise ValueError("Model identity or response completion differs from protocol")

    rng = np.random.default_rng(20261128)
    rows = []
    decisive_pair_count = 0
    decisive_pair_correct = 0
    pair_correct = 0
    pair_ties = 0
    for item, stimulus in zip(manifest["items"], protocol["items"], strict=True):
        if item["item_id"] != stimulus["item_id"] or item["item_id"] not in by_item:
            raise ValueError("Sample, protocol and calls have different item order or coverage")
        answer = by_item[item["item_id"]]["answer"]
        ranking = parse_ranking(answer)
        ordered_filenames = [image["filename"] for image in stimulus["images"]]
        labels = {image["filename"]: image for image in item["images"]}
        counts = [labels[name] for name in ordered_filenames]
        pv = np.array([image["exposures"] for image in counts])
        clicks = np.array([image["clicks"] for image in counts])
        rates = clicks / pv
        predicted = ["ABC".index(label) for label in ranking]
        predicted_position = {image: position for position, image in enumerate(predicted)}
        winner = int(np.argmax(rates))
        posterior = rng.beta(clicks + 1, pv - clicks + 1, size=(20000, 3))
        correct_pairs = 0
        for left, right in ((0, 1), (0, 2), (1, 2)):
            comparison = clicks[left] * pv[right] - clicks[right] * pv[left]
            if comparison == 0:
                pair_ties += 1
            else:
                correct = (predicted_position[left] < predicted_position[right]) == (comparison > 0)
                correct_pairs += int(correct)
                pair_correct += int(correct)
            probability = float(np.mean(posterior[:, left] > posterior[:, right]))
            if probability >= 0.95 or probability <= 0.05:
                decisive_pair_count += 1
                decisive_pair_correct += int(
                    (predicted_position[left] < predicted_position[right]) == (probability > 0.5)
                )
        rows.append({
            "item_id": item["item_id"],
            "model_ranking": ranking,
            "observed_ctr_by_label": {label: round(float(rates[index]), 6) for index, label in enumerate("ABC")},
            "exposures_by_label": {label: int(pv[index]) for index, label in enumerate("ABC")},
            "clicks_by_label": {label: int(clicks[index]) for index, label in enumerate("ABC")},
            "observed_top1_correct": int(predicted[0] == winner),
            "posterior_top1_probability": round(float(np.mean(np.argmax(posterior, axis=1) == predicted[0])), 6),
            "observed_pair_correct": correct_pairs,
        })

    top1 = np.array([row["observed_top1_correct"] for row in rows], dtype=float)
    expected = np.array([row["posterior_top1_probability"] for row in rows])
    indices = rng.integers(0, len(rows), size=(20000, len(rows)))
    report = {
        "evaluation_status": "exploratory_third_party_mirror",
        "unit": "test item; three image-disjoint creatives each with at least 1000 exposures",
        "model": protocol["model"],
        "model_calls": len(calls),
        "prompt_tokens": sum(record["raw_response"]["usage"]["prompt_tokens"] for record in calls),
        "completion_tokens": sum(record["raw_response"]["usage"]["completion_tokens"] for record in calls),
        "elapsed_call_seconds": round(sum(record["elapsed_seconds"] for record in calls), 3),
        "sample_items": len(rows),
        "images": len(rows) * 3,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "protocol_sha256": protocol_hash,
        "calls_sha256": hashlib.sha256(calls_bytes).hexdigest(),
        "observed_top1_accuracy": float(top1.mean()),
        "observed_top1_correct": int(top1.sum()),
        "observed_top1_95pct_item_bootstrap_interval": np.quantile(top1[indices].mean(axis=1), [0.025, 0.975]).tolist(),
        "posterior_expected_top1_accuracy": float(expected.mean()),
        "posterior_expected_top1_95pct_item_bootstrap_interval": np.quantile(expected[indices].mean(axis=1), [0.025, 0.975]).tolist(),
        "random_top1_reference": 1 / 3,
        "observed_pairwise_accuracy": pair_correct / (len(rows) * 3 - pair_ties),
        "observed_pairwise_correct": pair_correct,
        "observed_pairwise_ties": pair_ties,
        "posterior_95pct_decisive_pairs": decisive_pair_count,
        "posterior_95pct_decisive_pair_accuracy": decisive_pair_correct / decisive_pair_count if decisive_pair_count else None,
        "scope": "Observational advertising clicks; not randomized creative effect or target-business calibration",
        "items": rows,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "items"}, ensure_ascii=False))


if __name__ == "__main__":
    main()

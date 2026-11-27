"""Compare MarketBench SSR numerics with the official PyMC Labs implementation."""

import argparse
import hashlib
import json
import runpy
from pathlib import Path

import numpy as np

from marketbench.ssr import score


CASES = [
    {
        "name": "two_anchor_sets",
        "response": [0.8, -0.2, 0.56],
        "anchors": [
            [[-1, 0, 0], [-0.4, 0.9, 0], [0, 0, 1], [0.6, 0.8, 0], [1, 0, 0]],
            [[-0.7, 0.1, 0.7], [-0.5, -0.5, 0.7], [0.1, 0.2, 1], [0.7, -0.1, 0.7], [0.9, -0.3, 0.1]],
        ],
        "temperature": 0.75,
    },
    {
        "name": "equal_similarity_boundary",
        "response": [1, 0, 0],
        "anchors": [[[1, 0, 0]] * 5],
        "temperature": 1.0,
    },
]


def verify(reference_path: Path) -> dict:
    official = runpy.run_path(str(reference_path))
    results = []
    for case in CASES:
        response = np.asarray([case["response"]], dtype=float)
        pmfs = [official["response_embeddings_to_pmf"](response, np.asarray(anchors, dtype=float).T, epsilon=1e-6)[0] for anchors in case["anchors"]]
        expected = official["scale_pmf"](np.mean(pmfs, axis=0), case["temperature"])
        actual = np.asarray(score(case["response"], case["anchors"], temperature=case["temperature"])["intent_distribution"])
        np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)
        results.append({"name": case["name"], "official_pmf": expected.tolist(), "marketbench_pmf": actual.tolist(), "maximum_absolute_difference": float(np.max(np.abs(actual - expected)))})
    return {"source": "https://github.com/pymc-labs/semantic-similarity-rating/blob/main/semantic_similarity_rating/compute.py", "official_source_sha256": hashlib.sha256(reference_path.read_bytes()).hexdigest(), "epsilon": 1e-6, "cases": results, "status": "pass"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("official_compute_py", type=Path)
    parser.add_argument("report_json", type=Path)
    arguments = parser.parse_args()
    result = verify(arguments.official_compute_py)
    arguments.report_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": result["status"], "source_sha256": result["official_source_sha256"], "cases": len(result["cases"]), "maximum_absolute_difference": max(case["maximum_absolute_difference"] for case in result["cases"])}, ensure_ascii=False))

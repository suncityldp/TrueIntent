"""Compare single-row and batched vector cache I/O using isolated temporary databases."""

import hashlib
import tempfile
import time
from pathlib import Path
from statistics import median

from trueintent import storage


def benchmark(directory):
    timings = {key: [] for key in ("single_write", "batch_write", "single_read", "batch_read")}
    vectors = {
        hashlib.sha256(str(i).encode()).hexdigest(): [((i + j) % 1024) / 1024 for j in range(1024)]
        for i in range(200)
    }
    for repeat in range(5):
        for mode in ("batch", "single") if repeat % 2 else ("single", "batch"):
            storage.DB_PATH = Path(directory) / f"{repeat}-{mode}.db"
            with storage.connect() as db:
                assert db.execute("SELECT count(*) FROM model_cache").fetchone()[0] == 0
            start = time.perf_counter()
            if mode == "single":
                for key, vector in vectors.items():
                    storage.set_model_cache(key, "embedding", {"vector": vector})
            else:
                storage.cache_vectors(vectors)
            written = time.perf_counter()
            if mode == "single":
                saved = {k: storage.get_model_cache(k)["vector"] for k in vectors}
            else:
                saved = storage.get_cached_vectors(list(vectors))
            end = time.perf_counter()
            assert saved == vectors
            timings[mode + "_write"].append(1000 * (written - start))
            timings[mode + "_read"].append(1000 * (end - written))
    for key, values in timings.items():
        print(key, "ms", [round(v, 2) for v in values], "median", round(median(values), 2))
    for operation in ("read", "write"):
        print(
            operation,
            "speedup",
            round(median(timings["single_" + operation]) / median(timings["batch_" + operation]), 2),
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        benchmark(tmp)

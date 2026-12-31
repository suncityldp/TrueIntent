import hashlib
from pathlib import Path
from uuid import uuid4

import pytest
from trueintent import benchmark_runs, storage
from trueintent.benchmarks import REGISTRY


@pytest.mark.parametrize("error", [5, 32, 1314])
def test_K04_atomic_upload_retry(tmp_path, monkeypatch, error):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "db")
    calls = []
    original = Path.rename

    def rename(path, target):
        calls.append(target)
        if len(calls) == 1:
            exc = PermissionError("held")
            exc.winerror = error
            raise exc
        return original(path, target)

    monkeypatch.setattr(Path, "rename", rename)
    key = uuid4()

    def publish():
        benchmark_runs.save(
            key,
            "uci",
            REGISTRY["uci"],
            b"hello",
            "sample",
            {"artifact_id": str(key), "sha256": hashlib.sha256(b"hello").hexdigest()},
        )

    if error == 1314:
        with pytest.raises(PermissionError):
            publish()
        assert len(calls) == 1 and not benchmark_runs.list_runs()
    else:
        publish()
        assert len(calls) == 2 and len(benchmark_runs.list_runs()) == 1
        assert benchmark_runs.get(key)["manifest"]["source_bytes"] == 5

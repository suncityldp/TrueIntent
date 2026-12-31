"""Use actual 0.9.1 classes in a child process and disposable database, never the user's data."""

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

BASE = "8618c78f520da5689ed7b2970f6c86c244d81c51"
ROOT = Path(__file__).resolve().parents[1]


def test_version(stage, work):
    from fastapi.testclient import TestClient
    from trueintent import __version__, journey_business, journey_demo, storage
    from trueintent.api import app

    current = stage == "upgrade"
    assert __version__ == ("0.9.2" if current else "0.9.1")
    state = work / "before.json"
    with TestClient(app) as client:
        if stage == "seed":
            from test_business_training import synthetic_rows

            rows = synthetic_rows()
            stream = io.StringIO(newline="")
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            batch = client.post(
                "/api/business-data/imports",
                files={"file": ("synthetic.csv", stream.getvalue().encode())},
            ).json()
            trained = client.post(
                "/api/business-models/train",
                data={
                    "import_sha256": batch["sha256"],
                    "split": "experiment",
                    "calibration": "none",
                },
            )
            assert trained.status_code == 200, trained.text[:200]
            model = trained.json()
            report = client.post(
                "/api/journey/demo/run", json=journey_demo.draft("B")
            ).json()
            plan = {
                "campaign_id": "migration",
                "experiment_id": "old",
                "variant_id": "B",
                "sku_id": "AC-15",
                "audience_id": "panel",
                "measurement_start": "2090-01-01T00:00:00Z",
                "measurement_end": "2090-01-05T00:00:00Z",
                "use_frozen_weights": True,
            }
            binding = client.post("/api/journey/bind/" + report["id"], json=plan)
            assert binding.status_code == 200, binding.text[:240]
            state.write_text(
                json.dumps(
                    {"binding": binding.json(), "report": report, "model": model}
                ),
                encoding="utf8",
            )
        expected = json.loads(state.read_text(encoding="utf8"))
        model = expected["model"]
        report = expected["report"]
        assert client.get("/api/business-models/" + model["id"]).json() == model
        assert report == storage.get_journey_eval(report["id"])
        with storage.connect() as db:
            frozen = json.loads(
                db.execute("SELECT payload FROM journey_bindings").fetchone()[0]
            )
            assert frozen == expected["binding"]
            if current:
                journey_business.check_binding(frozen)
            assert db.execute("PRAGMA user_version").fetchone()[0] == (
                92 if current else 0
            )
        out = client.post(
            "/api/promotions/quote",
            json={"unit_price": "4000", "quantity": 1, "rules": []},
        )
        assert out.json()["final_price"] == "4000.00"
        if current:
            replay = client.post("/api/journey/replay/" + report["id"], json={})
            assert replay.status_code == 200 and replay.json()["steps"][0]["mae"] == 0
            from trueintent.migration_v092 import backup, restore_copy

            prior = list(work.glob("old.db.before092-*.bak"))
            assert len(prior) == 1
            with storage.connect() as db:
                backup(db, work / "archive.db")
            restore_copy(prior[0], work / "restored.db")
        return {
            "stage": stage,
            "version": __version__,
            "binding": frozen["binding_id"],
            "snapshot": report["snapshot_id"],
            "model": hashlib.sha256(
                (work / "business-models" / model["id"] / "models.joblib").read_bytes()
            ).hexdigest(),
        }


def run(out):
    scratch = ROOT / ".tmp"
    scratch.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=scratch, prefix="legacy092-"))
    archive = work / "base.zip"
    subprocess.run(
        [
            "git",
            "archive",
            "--format=zip",
            "-o",
            str(archive),
            BASE,
            "backend",
            "examples/journey-v090",
            "frontend/public",
        ],
        cwd=ROOT,
        check=True,
    )
    with ZipFile(archive) as src:
        src.extractall(work)
    checks = []
    for stage in ("seed", "upgrade", "restore"):
        current = stage == "upgrade"
        backend = (ROOT if current else work) / "backend"
        env = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join([str(backend), str(backend / "tests")]),
            TRUEINTENT_DB=str(
                work / ("restored.db" if stage == "restore" else "old.db")
            ),
            PYTHONUTF8="1",
        )
        cmd = [sys.executable, str(Path(__file__).resolve()), stage, str(work)]
        item = json.loads(subprocess.check_output(cmd, env=env, cwd=work))
        for k in ("binding", "snapshot", "model"):
            if checks:
                assert checks[0][k] == item[k]
        checks.append(item)
    (out / "legacy-rehearsal.json").write_text(
        json.dumps({"baseline": BASE, "checks": checks}, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(Path(sys.argv[1]))
    else:
        print(json.dumps(test_version(sys.argv[1], Path(sys.argv[2]))))

import json
import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from trueintent import (
    __version__,
    mcp_server,
    storage,
)
from trueintent import migration_v092 as migration
from trueintent import ocr_local as ocr
from trueintent.api import app

ROOT = Path(__file__).resolve().parents[2]


def test_K01_K08_protocol_snapshot():
    for f in (
        "frontend/package.json",
        "frontend/package-lock.json",
        "extensions/chrome-sidebar/manifest.json",
        ".agents/plugins/trueintent/plugin.json",
    ):
        data = json.loads((ROOT / f).read_text(encoding="utf8"))
        assert data["version"] == __version__ == "0.9.2"
        if "packages" in data:
            assert data["packages"][""]["version"] == __version__
        if "manifest_version" in data:
            assert (
                data["manifest_version"] == 3
                and "activeTab" in data["permissions"]
                and "<all_urls>" not in str(data)
            )
    expected = json.loads(
        (ROOT / "examples/v092/mcp-v091.json").read_text(encoding="utf8")
    )
    assert (
        len(expected) == 38 and sorted(t["name"] for t in mcp_server.TOOLS) == expected
    )


def test_K05_E2E_6(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite"
    monkeypatch.setattr(storage, "DB_PATH", path)
    with closing(sqlite3.connect(path)) as db:
        storage._initialize_tables(db, path)
        binding = (ROOT / "examples/journey-v090/features.json").read_text(
            encoding="utf8"
        )
        db.execute("INSERT INTO journey_evals VALUES ('old','2026',?)", (binding,))
        db.execute("INSERT INTO model_cache VALUES ('f','model','2026','{}')")
        db.execute("INSERT INTO experiments VALUES ('e','2026','{}')")
        db.execute("INSERT INTO prediction_locks VALUES ('e','2026','unchanged')")
        db.execute("INSERT INTO runs VALUES ('r','2026','{}')")
        db.commit()
        before = migration.counts(db)
        with pytest.raises(RuntimeError, match="migration_failure"):
            migration.upgrade(db, path, storage._initialize_tables, fault=True)
        assert migration.counts(db) == before and db.execute(
            "PRAGMA user_version"
        ).fetchone() == (0,)
        saved = migration.upgrade(db, path, storage._initialize_tables)
        assert saved and migration.upgrade(db, path, storage._initialize_tables) is None
        assert db.execute("SELECT payload FROM journey_evals").fetchone() == (binding,)
        assert db.execute(
            "SELECT snapshot_sha256 FROM prediction_locks"
        ).fetchone() == ("unchanged",)
        assert db.execute("PRAGMA user_version").fetchone() == (92,)
    storage.save_journey_eval(
        {"id": "new", "created_at": "today", "report_schema_version": 3}
    )
    assert storage.get_journey_eval("old") == json.loads(binding)
    with storage.connect() as db:
        archive = migration.backup(db, path)
    restored = tmp_path / "restored.sqlite"
    migration.restore_copy(saved, restored)
    with closing(sqlite3.connect(restored)) as db:
        assert migration.counts(db) == before and db.execute(
            "SELECT payload FROM journey_evals"
        ).fetchone() == (binding,)
    with closing(sqlite3.connect(archive)) as db:
        assert db.execute("SELECT COUNT(*) FROM journey_evals").fetchone() == (2,)
    with pytest.raises(FileExistsError):
        migration.restore_copy(saved, path)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "new.sqlite")
    with storage.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone() == (92,)


def test_K03_K04_token(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "mobile.db")
    with TestClient(app) as api:
        base = "/api/mobile-capture/sessions"
        s = api.post(base, json={"session_version": 2}).json()
        url = base + "/" + s["session_id"]
        assert "#" in s["mobile_url"] and s["token"] not in str(
            storage.get_mobile_capture_session(s["session_id"])
        )
        image = BytesIO()
        Image.new("RGB", (500, 720), "white").save(image, "PNG")
        kwargs = {
            "data": {"token": s["token"]},
            "files": {"files": ("sample.png", image.getvalue(), "image/png")},
        }
        assert api.post(url + "/upload", **kwargs).status_code == 200
        assert api.post(url + "/upload", **kwargs).status_code == 403
        assert api.get(url, headers={"X-Capture-Token": s["token"]}).status_code == 403
        assert (
            len(
                api.get(url, headers={"X-Capture-Token": s["owner_token"]}).json()[
                    "items"
                ]
            )
            == 1
        )
        assert (
            TestClient(app, client=("192.168.1.11", 1111))
            .get("/api/materials/images")
            .status_code
            == 403
        )


def test_F01_F02_F03():
    assert ocr.salience(120, 9, 8, 4) == 0.0375
    for height in [11, 12, 13]:
        rows = [
            {
                "text": t,
                "confidence": 1,
                "bounds": [0, y, 200, y + h],
                "height_px": h,
                "contrast": 4,
            }
            for t, y, h in [("到手价", 0, 100), ("仅限", 140, height)]
        ]
        pair = ocr.link_boxes(rows, [])[1][0]
        assert pair["score"] == height / 100
        assert pair["code"] == ("visually_buried_condition" if height < 12 else None)
        assert (
            pair["review_required"] and pair["benefit"] == 0 and pair["condition"] == 1
        )
    assert [ocr.visibility(top, top + 60, 0, 800) for top in [800, 760, 510]] == [
        "outside",
        "partial",
        "visible",
    ]
    assert ocr.visibility(700, 720, 0, None) == "unknown"


def test_F04_F05_F08():
    rows = [
        {"text": "仅限", "confidence": 0.9, "bounds": [1, y, 151, y + 30]}
        for y in [1160, 1161, 1500]
    ]
    assert len(ocr.unique_boxes(rows)) == 2
    assert ocr.inverse(20, 50, 400, 300, 90) == (50, 280)
    assert ocr.inverse(50, 280, 400, 300, 270) == (120, 50)
    assert ocr.salience(10, 9, None, 4) is None
    assert (
        ocr.contrast(Image.linear_gradient("L").convert("RGB"), [5, 5, 250, 250])
        is None
    )
    rows[0]["text"] = "到手价"
    rows[1]["text"] = "低至"
    assert len(ocr.link_boxes(rows, [])[0]) == 2 and not ocr.link_boxes(rows, [])[1]
    assert not ocr.link_boxes([], [])[1]
    frames = [
        ocr.Audit(
            material_id=str(i),
            sha256="a" * 64,
            reviewed=True,
            frame_id=str(i),
            offset_ms=i * 80,
        )
        for i in range(3)
    ]
    assert [f.offset_ms for f in frames] == [0, 80, 160] and all(
        "elapsed_seconds" not in f.model_dump() for f in frames
    )


def test_F07_missing_component(monkeypatch):
    def absent(_):
        raise ocr.metadata.PackageNotFoundError

    monkeypatch.setattr(ocr.metadata, "distribution", absent)
    result = TestClient(app).get("/api/materials/ocr-local/status").json()
    assert not result["available"] and result["reason"] == "not_installed"


def test_K03_revoke(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "revoke.db")
    with TestClient(app) as client:
        base = "/api/mobile-capture/sessions"
        session = client.post(base, json={"session_version": 2}).json()
        endpoint = base + "/" + session["session_id"]
        assert (
            client.delete(
                endpoint, headers={"X-Capture-Token": session["token"]}
            ).status_code
            == 403
        )
        assert (
            client.delete(
                endpoint, headers={"X-Capture-Token": session["owner_token"]}
            ).status_code
            == 200
        )
        assert (
            client.get(
                endpoint, headers={"X-Capture-Token": session["token"]}
            ).status_code
            == 404
        )


def test_J03_500_refund_reorders():
    import random
    from datetime import date
    from zoneinfo import ZoneInfo

    from trueintent.campaign_events import SettlementV2, event_index

    rng = random.Random(92)
    actual = SettlementV2.model_validate_json(
        (ROOT / "frontend/public/settlement-v2.json").read_text()
    )
    refund = next(e for e in actual.events if e.kind == "partial_refund")
    original = list(actual.events)
    for _ in range(500):
        actual.events = original + [refund] * rng.randint(1, 4)
        rng.shuffle(actual.events)
        dedup = event_index(actual, date(2026, 5, 1), ZoneInfo("Asia/Shanghai"))
        assert sum(map(len, dedup.values())) == len(original)
        assert (
            sum(
                e.amount_fen
                for e in dedup[refund.unit_id]
                if e.kind == "partial_refund"
            )
            == 10000
        )

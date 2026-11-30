"""Persistent local store, restart, and unsafe-file regression tests."""
import csv
import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import StringIO
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from connectors.backlink_providers import (
    CSVBacklinkProvider,
    FixtureSearch,
    ManualSearch,
)
from core.backlink_storage import APPLICATION_ID, LocalBacklinkDatabase
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import ANDROID, CAMERA, safe_csv

KEYWORD = "camera hành trình ô tô"
RIVAL = "competitor.example"
SNAPSHOT = "2026-11-28"
ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "pages/14_Backlink_Discovery.py"


def _local(workspace):
    return BacklinkDiscovery(local_db=LocalBacklinkDatabase(workspace))


def _own_csv():
    return (f"Linking page,Target page\nhttps://GARAGE.example./guide#top,{CAMERA}\n"
            f"https://garage.example/guide,{CAMERA}\n").encode()


def _rival_csv():
    return (f"source_url,target_url,anchor,context\nhttps://garage.example/rival,https://{RIVAL}/,Shared,gara\n"
            f"https://press.example/story,https://{RIVAL}/guide,=2+2,báo chí ô tô\n").encode()


def _seed(engine):
    engine.add_competitor(KEYWORD, RIVAL)
    own = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(_own_csv(), gsc=True), snapshot=SNAPSHOT)
    rival = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(_rival_csv()), competitor=RIVAL, snapshot=SNAPSHOT)
    gap = engine.gap(KEYWORD, CAMERA, RIVAL, own["id"], rival["id"])
    return own, gap


def test_import_gap_export_and_reload_in_fresh_process(tmp_path):
    engine = _local(tmp_path)
    own, gap = _seed(engine)
    assert own["evidence"]["duplicates"] == 1
    assert [r["hostname"] for r in engine.opportunities(gap["id"])] == ["press.example"]
    assert _seed(engine)[1]["id"] == gap["id"]
    assert len(engine.history(KEYWORD, CAMERA)) == 3
    other = engine.discover("android box ô tô", ANDROID, ManualSearch(["dealer.example | đại lý"]))
    engine.close()
    script = """
import json, sys
from pathlib import Path
from scripts.offline_guard import install
install(Path.cwd())
from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import CAMERA
workspace, run_id = sys.argv[1:]
engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(Path(workspace)))
print(json.dumps({'mode': engine.storage_mode, 'rows': engine.opportunities(run_id),
    'history': [r['id'] for r in engine.history('camera hành trình ô tô', CAMERA)]}))
"""
    output = subprocess.run([sys.executable, "-B", "-c", script, str(tmp_path), gap["id"]],
                            cwd=ROOT, check=True, capture_output=True, encoding="utf-8", timeout=25)
    saved = json.loads(output.stdout)
    assert saved["mode"] == "LOCAL_PERSISTENT" and saved["history"][0] == gap["id"]
    assert other["id"] not in saved["history"]
    assert saved["rows"][0]["verification"] == "UNVERIFIED"
    assert saved["rows"][0]["label"] == "IMPORTED"
    exported = safe_csv(saved["rows"], ("hostname", "anchor", "label")).decode("utf-8-sig")
    assert list(csv.DictReader(StringIO(exported))) == [
        {"hostname": "press.example", "anchor": "'=2+2", "label": "IMPORTED"}
    ]


def test_streamlit_reload_shows_saved_gap_and_fixture_mode_is_isolated(tmp_path, monkeypatch):
    import core.backlink_storage as storage

    engine = _local(tmp_path)
    _, gap = _seed(engine)
    mock_run = engine.discover(KEYWORD, CAMERA, FixtureSearch())
    assert engine.verify_fixture(mock_run["id"])["label"] == "MOCK"
    assert engine.verify_fixture(mock_run["id"])["cached"] == 3
    engine.close()
    factory = storage.LocalBacklinkDatabase
    # The page resolves its factory on each fresh script run. Preserve the type check in the service.
    monkeypatch.setattr(storage, "LocalBacklinkDatabase", lambda: factory(tmp_path))
    monkeypatch.setenv("HTD_BACKLINK_LOCAL_PERSISTENT", "1")
    first = AppTest.from_file(str(PAGE)).run(timeout=15)
    assert not first.exception
    next(w for w in first.selectbox if w.label == "Kết quả đã lưu").set_value(gap["id"]).run(timeout=15)
    next(w for w in first.button if w.label == "Mở kết quả đã lưu").click().run(timeout=15)
    first.run(timeout=15)
    assert list(first.dataframe[0].value["hostname"]) == ["press.example"]
    restarted = AppTest.from_file(str(PAGE)).run(timeout=15)
    assert not restarted.exception
    assert any("LOCAL_PERSISTENT" in item.value for item in restarted.caption)
    assert any(gap["id"] in widget.options or gap["id"][:8] in " ".join(widget.options)
               for widget in restarted.selectbox if widget.label == "Kết quả đã lưu")
    monkeypatch.delenv("HTD_BACKLINK_LOCAL_PERSISTENT")
    fixture = AppTest.from_file(str(PAGE)).run(timeout=15)
    assert not fixture.exception and any("FIXTURE · SQLite tạm" in item.value for item in fixture.caption)
    assert not fixture.dataframe


def test_concurrent_bootstrap_and_reimports_share_one_run(tmp_path):
    def ingest(_):
        engine = _local(tmp_path)
        return engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(_own_csv(), gsc=True),
                                       snapshot=SNAPSHOT)["id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        run_ids = list(pool.map(ingest, range(8)))
    assert len(set(run_ids)) == 1
    db = _local(tmp_path).db
    assert db.fetch_one("SELECT COUNT(*) AS n FROM backlink_claims")["n"] == 1
    assert db.fetch_one("SELECT COUNT(*) AS n FROM audit_logs")["n"] == 1
    assert db.fetch_all("PRAGMA foreign_key_check") == []


def test_persistent_backup_and_reopen_restored_database(tmp_path):
    engine = _local(tmp_path)
    _, gap = _seed(engine)
    restored_workspace = tmp_path / "restore"
    dest = restored_workspace / "data" / "backlink_local" / "backlinks.sqlite3"
    dest.parent.mkdir(parents=True)
    with engine.db.connect(write=False) as source, closing(sqlite3.connect(dest)) as backup:
        source.backup(backup)
    restored = _local(restored_workspace)
    assert restored.db.fetch_one("PRAGMA application_id")["application_id"] == APPLICATION_ID
    assert restored.db.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert restored.opportunities(gap["id"]) == engine.opportunities(gap["id"])
    assert restored.db.fetch_all("SELECT * FROM audit_logs") == engine.db.fetch_all("SELECT * FROM audit_logs")
    with restored.db.connect() as conn:
        conn.execute("PRAGMA user_version = 77")
    with pytest.raises(ValueError, match="BACKLINK_SCHEMA_UNSUPPORTED"):
        _local(restored_workspace)


def test_foreign_sqlite_and_hardlinked_sidecar_are_rejected(tmp_path):
    dest = tmp_path / "data" / "backlink_local" / "backlinks.sqlite3"
    dest.parent.mkdir(parents=True)
    with closing(sqlite3.connect(dest)) as conn:
        conn.execute("CREATE TABLE foreign_record(value TEXT)")
        conn.commit()
    before = dest.read_bytes()
    with pytest.raises(PermissionError, match="BACKLINK_FOREIGN_DATABASE"):
        _local(tmp_path)
    assert dest.read_bytes() == before

    second = tmp_path / "second"
    second.mkdir()
    engine = _local(second)
    guard = tmp_path / "synthetic-sidecar"
    guard.write_bytes(b"untouched")
    os.link(guard, str(engine.db.db_path) + "-wal")
    with pytest.raises(PermissionError, match="BACKLINK_UNSAFE_LOCAL_PATH"):
        engine.history(KEYWORD, CAMERA)
    assert guard.read_bytes() == b"untouched"


@pytest.mark.parametrize("bad", [b"source_url\n\"unclosed", b"source_url,Source URL\na,b\n", b"source_url\n\x00"])
def test_malformed_upload_never_writes_a_record(tmp_path, bad):
    engine = _local(tmp_path)
    with pytest.raises(ValueError):
        engine.import_backlinks("topic d'essai ; ?", CAMERA, CSVBacklinkProvider(bad))
    assert not engine.history("topic d'essai ; ?", CAMERA)
    run = engine.discover("topic d'essai ; ?", CAMERA, ManualSearch(["garage.example | O'Reilly, workshop"]))
    assert engine.opportunities(run["id"])[0]["context"] == "O'Reilly, workshop"
    assert not engine.history("topic d'essai", CAMERA)

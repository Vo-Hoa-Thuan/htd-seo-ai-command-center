"""Regression tests for QA15. All database and URL canaries are synthetic."""
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from connectors.backlink_http import FetchResult, Response, SafeHTTPFetcher
from connectors.backlink_providers import CSVBacklinkProvider, FixtureSearch
from core.backlink_schema import migrate_fixture
from core.backlink_storage import LocalBacklinkDatabase
from core.backlink_urls import normalize_external_url
from core.config import settings
from core.db import DatabaseManager, db_manager
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import CAMERA, safe_csv

KEYWORD = "camera hành trình ô tô"
CANARY = "qa22-placeholder"


def _candidate(workspace: Path):
    return workspace / "data" / "backlink_local" / "backlinks.sqlite3"


def test_qa15_01_configured_main_path_is_never_created(tmp_path, monkeypatch):
    candidate = _candidate(tmp_path)
    monkeypatch.setattr(settings, "sqlite_path", candidate)
    monkeypatch.setattr(db_manager, "db_path", candidate)
    with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
        LocalBacklinkDatabase(tmp_path)
    assert not candidate.parent.exists()


def test_qa15_02_import_never_stores_or_exports_url_tokens(tmp_path):
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path))
    data = f"source_url,target_url\nhttps://garage.example/guide?access_token={CANARY},{CAMERA}\n".encode()
    run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(data), snapshot="2026-11-28")
    rows = engine.opportunities(run["id"])
    assert CANARY.encode() not in safe_csv(rows, ("source_url", "target_url"))
    assert CANARY.encode() not in engine.db.db_path.read_bytes()
    assert run["evidence"]["error_count"] == 1


def _canary(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE canary(value TEXT)")
        conn.execute("INSERT INTO canary VALUES ('unchanged')")
        conn.commit()
    return path.read_bytes()


def _unchanged(path, before):
    assert path.read_bytes() == before
    assert not any(path.with_name(path.name + s).exists() for s in ("-journal", "-wal", "-shm"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT * FROM canary").fetchall() == [("unchanged",)]
        assert conn.execute("SELECT name FROM sqlite_master").fetchall() == [("canary",)]


@pytest.mark.parametrize("alias", ["absolute", "relative", "case", "environment", "database_url"])
def test_existing_application_canary_cannot_be_opened(tmp_path, monkeypatch, alias):
    candidate = _candidate(tmp_path)
    before = _canary(candidate)
    monkeypatch.chdir(tmp_path)
    if alias == "environment":
        monkeypatch.setenv("SQLITE_PATH", str(candidate))
    elif alias == "database_url":
        monkeypatch.setenv("DATABASE_URL", "sqlite:///" + candidate.as_posix())
    else:
        value = candidate
        if alias == "relative":
            value = Path("data/backlink_local/../backlink_local/backlinks.sqlite3")
        elif alias == "case" and os.name == "nt":
            value = Path(str(candidate).swapcase())
            assert str(value) != str(candidate)
        monkeypatch.setattr(settings, "sqlite_path", value)
    with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
        LocalBacklinkDatabase(tmp_path)
    _unchanged(candidate, before)


def test_hardlink_alias_and_a_new_override_on_an_existing_open_store(tmp_path, monkeypatch):
    canary = tmp_path / "app.sqlite"
    before = _canary(canary)
    candidate = _candidate(tmp_path)
    candidate.parent.mkdir(parents=True)
    os.link(canary, candidate)
    monkeypatch.setenv("SQLITE_PATH", str(canary))
    with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
        LocalBacklinkDatabase(tmp_path)
    _unchanged(canary, before)
    candidate.unlink()
    local = LocalBacklinkDatabase(tmp_path)
    safe_before = candidate.read_bytes()
    monkeypatch.setenv("SQLITE_PATH", str(candidate))
    with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
        local.execute("CREATE TABLE should_never_exist(value TEXT)")
    assert candidate.read_bytes() == safe_before
    assert not candidate.with_name(candidate.name + "-journal").exists()


def test_symlink_alias_to_file_is_rejected(tmp_path, monkeypatch, record_property):
    canary = tmp_path / "app.sqlite"
    before = _canary(canary)
    candidate = _candidate(tmp_path)
    candidate.parent.mkdir(parents=True)
    monkeypatch.setenv("SQLITE_PATH", str(canary))
    try:
        candidate.symlink_to(canary)
    except OSError as exc:
        if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
            raise
        record_property("native_symlink", "unavailable: Windows privilege 1314")
        # Exercise fail-closed link metadata independently when the OS will
        # not let the test account create native symlinks.
        import stat
        from types import SimpleNamespace

        import core.backlink_storage as storage

        original = Path.lstat

        def lstat(path):
            if path == candidate:
                return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0, st_nlink=1)
            return original(path)

        with monkeypatch.context() as patch:
            patch.setattr(Path, "lstat", lstat)
            with pytest.raises(PermissionError, match="BACKLINK_UNSAFE_LOCAL_PATH"):
                storage._check_path(candidate)
        _unchanged(canary, before)
        return
    record_property("native_symlink", "exercised")
    with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
        LocalBacklinkDatabase(tmp_path)
    _unchanged(canary, before)


def test_junction_or_symlinked_directory_is_rejected(tmp_path, monkeypatch):
    foreign = tmp_path / "foreign"
    canary = foreign / "backlinks.sqlite3"
    before = _canary(canary)
    candidate = _candidate(tmp_path)
    candidate.parent.parent.mkdir()
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(candidate.parent), str(foreign)],
                       check=True, capture_output=True, timeout=10)
    else:
        candidate.parent.symlink_to(foreign, target_is_directory=True)
    monkeypatch.setenv("SQLITE_PATH", str(canary))
    try:
        with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
            LocalBacklinkDatabase(tmp_path)
        _unchanged(canary, before)
    finally:
        if os.name == "nt":
            candidate.parent.rmdir()  # Remove the verified junction, not its target.
        else:
            candidate.parent.unlink()


@pytest.mark.parametrize("setting,value", [
    ("SQLITE_PATH", ""), ("DATABASE_URL", "sqlite:///"), ("DATABASE_URL", "sqlite:///:memory:"),
    ("DATABASE_URL", "sqlite:///file:unspecified?mode=rwc"),
])
def test_unsafe_database_configuration_fails_closed(tmp_path, monkeypatch, setting, value):
    monkeypatch.setenv(setting, value)
    with pytest.raises(PermissionError, match="BACKLINK_DB_CONFIGURATION_UNSAFE"):
        LocalBacklinkDatabase(tmp_path)
    assert not _candidate(tmp_path).parent.exists()


def test_valid_local_store_keeps_nonexistent_application_path_nonexistent(tmp_path, monkeypatch):
    app = tmp_path / "new-application.db"
    monkeypatch.setenv("SQLITE_PATH", str(app))
    local = LocalBacklinkDatabase(tmp_path)
    assert local.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert not app.exists()
    if os.name == "nt":
        # The main DB and containing directory are pinned for the connection.
        with local.connect(write=False):
            with pytest.raises(OSError):
                local.db_path.rename(local.db_path.with_suffix(".moved"))
            with pytest.raises(OSError):
                local.db_path.parent.rename(local.db_path.parent.with_name("moved"))


def test_fixture_migration_never_overlaps_application_db(tmp_path, monkeypatch):
    candidate = tmp_path / "app.sqlite"
    before = _canary(candidate)
    monkeypatch.setattr(settings, "sqlite_path", candidate)
    with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
        migrate_fixture(DatabaseManager(candidate))
    _unchanged(candidate, before)


def test_streamlit_reports_database_conflict_without_create(tmp_path, monkeypatch):
    from core import backlink_storage

    candidate = _candidate(tmp_path)
    monkeypatch.setenv("SQLITE_PATH", str(candidate))
    monkeypatch.setenv("HTD_BACKLINK_LOCAL_PERSISTENT", "1")
    monkeypatch.setattr(backlink_storage, "LocalBacklinkDatabase", lambda: LocalBacklinkDatabase(tmp_path))
    page = Path(__file__).resolve().parents[1] / "pages" / "14_Backlink_Discovery.py"
    app = AppTest.from_file(str(page)).run(timeout=15)
    assert not app.exception
    assert any("Đã chặn SQLite Backlink" in item.value for item in app.error)
    assert all(str(candidate) not in item.value for item in app.error)
    assert not candidate.parent.exists()


@pytest.mark.parametrize("name", [
    "token", "ACCESS_TOKEN", "refresh_token", "api-key", "apikey", "key", "password", "secret",
    "authorization", "auth", "session", "sessionid", "signature", "credential", "code", "jwt",
    "X-Amz-Signature", "X-Goog-Credential", "sig", "%61ccess%5ftoken", "%2561ccess%255ftoken",
    "x-api-key", "cookie", "session_cookie",
])
def test_sensitive_query_names_do_not_reach_storage_output_or_normalization(tmp_path, caplog, name):
    engine = BacklinkDiscovery()
    try:
        source = f"https://garage.example/guide?view=list&{name}={CANARY}&{name}=second"
        raw = f"source_url,target_url\n{source},{CAMERA}\n".encode()
        for gsc in (False, True):
            run = engine.import_backlinks(KEYWORD, CAMERA, CSVBacklinkProvider(raw, gsc=gsc))
            assert run["evidence"]["accepted"] == 0
            assert run["evidence"]["error_count"] == 1
        with pytest.raises(ValueError) as err:
            normalize_external_url(source)
        assert str(err.value) == "URL_CREDENTIAL_NOT_ALLOWED"
        assert CANARY not in caplog.text
        assert CANARY.encode() not in engine.db.db_path.read_bytes()
    finally:
        engine.close()


def test_url_userinfo_fragment_malformed_and_unsigned_identity():
    for url in (
        f"https://guest:{CANARY}@garage.example/path",
        f"https://garage.example/path#section?access_token={CANARY}",
        f"https://garage.example/path#view%26token%3D{CANARY}",
        f"https://garage.example:{CANARY}/",
        f"https://garage.example/path?token=%GG{CANARY}",
    ):
        with pytest.raises(ValueError) as err:
            normalize_external_url(url)
        assert CANARY not in str(err.value)
    url = "https://garage.example/Guide?sku=1&label=x%2By&sku=2"
    assert normalize_external_url(url + "#intro") == url
    transport = Mock()
    resolver = Mock()
    fetcher = SafeHTTPFetcher(approved_urls=[url], mock=True, resolver=resolver, request=transport)
    with pytest.raises(ValueError, match="URL_CREDENTIAL_NOT_ALLOWED"):
        fetcher.fetch(url + f"&authorization={CANARY}")
    transport.assert_not_called()
    resolver.assert_not_called()


def test_new_mock_evidence_rejects_credentials_and_does_not_log_payload(tmp_path, caplog):
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path))
    run = engine.discover(KEYWORD, CAMERA, FixtureSearch())
    fetching = Mock()
    fetching.fetch.return_value = FetchResult(
        f"https://garage.example/story?sig={CANARY}", Response(200, {}, b"<p>fixture</p>"), 0,
    )
    engine.verify_fixture(run["id"], fetcher=fetching)
    for row in engine.opportunities(run["id"]):
        assert row["fetch_url"] == "" and row["verification"] == "UNKNOWN"
    assert CANARY not in caplog.text
    assert CANARY.encode() not in engine.db.db_path.read_bytes()


def test_legacy_credentials_are_hidden_in_rows_cache_ui_and_csv(tmp_path, monkeypatch):
    engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(tmp_path))
    run = engine.discover(KEYWORD, CAMERA, FixtureSearch())
    engine.verify_fixture(run["id"])
    saved = engine.opportunities(run["id"])[0]
    unsafe = f"https://garage.example/legacy?credential={CANARY}"
    engine.db.execute("UPDATE backlink_observations SET final_url=? WHERE source_url=?", (unsafe, saved["source_url"]))
    assert not engine._cached(saved["source_url"], CAMERA)
    engine.db.execute("UPDATE backlink_claims SET source_url=?, variants_json=? WHERE run_id=? AND source_url=?",
                      (unsafe, json.dumps([{"context": unsafe}, {"context": "ordinary"}]), run["id"], saved["source_url"]))
    rows = engine.opportunities(run["id"])
    assert any(row.get("legacy_urls_hidden") and not row["source_url"] for row in rows)
    assert CANARY not in json.dumps(rows)
    assert CANARY.encode() not in safe_csv(rows, ("source_url", "claim_variants"))
    assert CANARY.encode() not in safe_csv([{"source_url": unsafe, "context": unsafe}], ("source_url", "context"))
    assert CANARY.encode() in engine.db.db_path.read_bytes()  # The legacy fixture was not silently mutated.
    from core import backlink_storage
    monkeypatch.setattr(backlink_storage, "LocalBacklinkDatabase", lambda: engine.db)
    monkeypatch.setenv("HTD_BACKLINK_LOCAL_PERSISTENT", "1")
    page = Path(__file__).resolve().parents[1] / "pages" / "14_Backlink_Discovery.py"
    app = AppTest.from_file(str(page)).run(timeout=15)
    assert not app.exception
    assert any("URL cũ không an toàn" in element.value for element in app.warning)
    assert CANARY not in app.dataframe[0].value.to_json()

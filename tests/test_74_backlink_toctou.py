"""Storage isolation at the boundary before SQLite opens its file."""
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from connectors.backlink_providers import CSVBacklinkProvider
from core import backlink_win32
from core.backlink_storage import SIDECARS, LocalBacklinkDatabase
from services.backlink_discovery import BacklinkDiscovery
from services.backlink_evidence import CAMERA

ROOT = Path(__file__).resolve().parents[1]


def test_qa15_05_rename_is_denied_before_sqlite_opens(tmp_path, monkeypatch, record_property):
    local = LocalBacklinkDatabase(tmp_path)
    original = sqlite3.connect
    checked = []

    def open_at_boundary(path, *args, **kwargs):
        if os.name == "nt":
            record_property("filesystem", "REAL: Windows rename before SQLite open")
            with pytest.raises(OSError) as denied:
                os.replace(path, local.db_path.with_suffix(".moved"))
            assert denied.value.winerror in (5, 32)
        else:
            record_property("filesystem", "NOT_VERIFIED: Windows sharing on this platform")
        checked.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", open_at_boundary)
    with local.connect() as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert checked == [str(local.db_path)]


def _make_canary(path):
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE canary(value TEXT)")
        conn.execute("INSERT INTO canary VALUES ('preserved')")
        conn.commit()


def _fingerprint(path):
    meta = path.stat()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        schema = conn.execute("SELECT sql FROM sqlite_schema ORDER BY name").fetchall()
        return (sha256(path.read_bytes()).hexdigest(), meta.st_dev, meta.st_ino, schema,
                conn.execute("SELECT COUNT(*) FROM canary").fetchone(),
                conn.execute("PRAGMA integrity_check").fetchone())


def _assert_preserved(path, before):
    assert _fingerprint(path) == before
    assert not any(path.with_name(path.name + suffix).exists() for suffix in SIDECARS)


def test_boundary_guards_existing_and_new_file_and_parent(tmp_path, monkeypatch, record_property):
    if os.name != "nt":
        record_property("filesystem", "NOT_VERIFIED: Windows sharing on this platform")
        with pytest.raises(PermissionError, match="STORAGE_ISOLATION_BLOCKED"):
            LocalBacklinkDatabase(tmp_path)
        return
    record_property("filesystem", "REAL: NTFS file replacement and parent rename")
    candidate = tmp_path / "data" / "backlink_local" / "backlinks.sqlite3"
    spare = tmp_path / "spare.sqlite"
    _make_canary(spare)
    before = _fingerprint(spare)
    monkeypatch.setenv("SQLITE_PATH", str(spare))
    original = sqlite3.connect
    checked = []

    def open_at_boundary(path, *args, **kwargs):
        assert Path(path) == candidate and candidate.exists()
        for source, destination in (
            (spare, candidate),
            (candidate.parent, candidate.parent.with_name("moved")),
            (candidate.parent.parent, tmp_path / "moved-data"),
        ):
            with pytest.raises(OSError) as denied:
                os.replace(source, destination)
            assert denied.value.winerror in (5, 32)
        checked.append(candidate.stat().st_size)
        return original(path, *args, **kwargs)

    assert not candidate.exists()
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", open_at_boundary)
        local = LocalBacklinkDatabase(tmp_path)
        assert local.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert len(checked) == 2 and checked[0] == 0 and checked[1] > 0
    _assert_preserved(spare, before)


@pytest.mark.parametrize("suffix", ["", *SIDECARS])
def test_hardlink_substitution_rejected_before_open_and_before_acl_changes(tmp_path, monkeypatch, suffix):
    storage = LocalBacklinkDatabase(tmp_path)
    app = tmp_path / "application.sqlite"
    _make_canary(app)
    before = _fingerprint(app)
    monkeypatch.setenv("SQLITE_PATH", str(app))
    target = storage.db_path.with_name(storage.db_path.name + suffix)
    if not suffix:
        target.rename(target.with_suffix(".previous"))
    os.link(app, target)
    with monkeypatch.context() as patch:
        sqlite_open = Mock()
        acl_update = Mock()
        patch.setattr(sqlite3, "connect", sqlite_open)
        patch.setattr(backlink_win32, "private_acl", acl_update)
        with pytest.raises(PermissionError, match="BACKLINK_DB_PATH_COLLISION"):
            storage.fetch_one("PRAGMA integrity_check")
        sqlite_open.assert_not_called()
        acl_update.assert_not_called()
    _assert_preserved(app, before)


def test_junction_substitution_never_reaches_the_vfs(tmp_path, monkeypatch, record_property):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    storage = LocalBacklinkDatabase(workspace)
    other = tmp_path / "other"
    other.mkdir()
    app = other / storage.db_path.name
    _make_canary(app)
    before = _fingerprint(app)
    folder = storage.db_path.parent
    folder.rename(folder.with_name("original"))
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(folder), str(other)],
                   check=True, capture_output=True, timeout=10)
    record_property("filesystem", "REAL: NTFS junction")
    try:
        with monkeypatch.context() as patch:
            sqlite_open = Mock()
            patch.setattr(sqlite3, "connect", sqlite_open)
            with pytest.raises(PermissionError, match="BACKLINK_UNSAFE_LOCAL_PATH"):
                storage.fetch_one("PRAGMA integrity_check")
            sqlite_open.assert_not_called()
        _assert_preserved(app, before)
    finally:
        folder.rmdir()


def test_native_file_symlink_rejection_or_explicit_privilege_limit(tmp_path, monkeypatch, record_property):
    from types import SimpleNamespace

    import core.backlink_storage as storage

    local = LocalBacklinkDatabase(tmp_path)
    app = tmp_path / "application.sqlite"
    _make_canary(app)
    before = _fingerprint(app)
    candidate = local.db_path
    candidate.rename(candidate.with_suffix(".previous"))
    try:
        candidate.symlink_to(app)
    except OSError as exc:
        if exc.winerror != 1314:
            raise
        record_property("filesystem", "MOCK reparse metadata; native symlink NOT_VERIFIED (1314)")
        original = Path.lstat

        def lstat(path):
            if path == candidate:
                return SimpleNamespace(st_mode=0o120000, st_file_attributes=0x400, st_nlink=1)
            return original(path)

        with monkeypatch.context() as patch:
            patch.setattr(Path, "lstat", lstat)
            with pytest.raises(PermissionError, match="BACKLINK_UNSAFE_LOCAL_PATH"):
                storage._check_path(candidate)
    else:
        record_property("filesystem", "REAL: NTFS file symlink")
        with monkeypatch.context() as patch:
            sqlite_open = Mock()
            patch.setattr(sqlite3, "connect", sqlite_open)
            with pytest.raises(PermissionError, match="BACKLINK_UNSAFE_LOCAL_PATH"):
                local.fetch_one("PRAGMA integrity_check")
            sqlite_open.assert_not_called()
    _assert_preserved(app, before)


def test_unavailable_os_protection_blocks_before_open_and_surfaces_status(tmp_path, monkeypatch):
    def unsupported(_):
        raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)

    monkeypatch.setattr(backlink_win32, "require_ntfs", unsupported)
    sqlite_open = Mock()
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", sqlite_open)
        with pytest.raises(PermissionError, match="STORAGE_ISOLATION_BLOCKED"):
            LocalBacklinkDatabase(tmp_path)
        sqlite_open.assert_not_called()
    assert not (tmp_path / "data").exists()
    monkeypatch.setenv("HTD_BACKLINK_LOCAL_PERSISTENT", "1")
    page = ROOT / "pages" / "14_Backlink_Discovery.py"
    app = AppTest.from_file(str(page)).run(timeout=15)
    assert not app.exception
    assert any("STORAGE_ISOLATION_BLOCKED" in err.value for err in app.error)
    assert not any("FIXTURE" in item.value for item in app.caption)


def test_win32_locks_release_after_rollback_and_process_exit(tmp_path):
    storage = LocalBacklinkDatabase(tmp_path)
    with pytest.raises(RuntimeError, match="stop synthetic transaction"), storage.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE transient(value TEXT)")
        raise RuntimeError("stop synthetic transaction")
    assert "transient" not in storage.list_tables()
    script = """
import sys
from pathlib import Path
from scripts.offline_guard import install
install(Path.cwd())
from core.backlink_storage import LocalBacklinkDatabase
with LocalBacklinkDatabase(Path(sys.argv[1])).connect():
    print("PINNED", flush=True)
    sys.stdin.read()
"""
    with subprocess.Popen([sys.executable, "-B", "-c", script, str(tmp_path)], cwd=ROOT,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            assert child.stdout.readline().strip() == "PINNED"
            with pytest.raises(OSError):
                storage.db_path.rename(storage.db_path.with_suffix(".moved"))
        finally:
            child.kill()
            child.communicate(timeout=10)
    moved = storage.db_path.rename(storage.db_path.with_suffix(".moved"))
    moved.rename(storage.db_path)
    assert LocalBacklinkDatabase(tmp_path).fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"


def test_legacy_root_upgrade_does_not_propagate_acl_to_existing_children(tmp_path):
    def sddl(path):
        env = dict(os.environ, HTD_QA23_CANARY_PATH=str(path))
        return subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "(Get-Acl -LiteralPath $env:HTD_QA23_CANARY_PATH).Sddl"],
            env=env, text=True, timeout=15,
        ).strip()

    folder = tmp_path / "data" / "backlink_local"
    folder.mkdir(parents=True)
    canary = tmp_path / "canary.sqlite"
    _make_canary(canary)
    before = _fingerprint(canary)
    old_acl = sddl(canary)
    os.link(canary, folder / "unrelated")
    local = LocalBacklinkDatabase(tmp_path)
    assert local.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    with backlink_win32.pin(folder, directory=True) as (handle, _):
        assert backlink_win32.private_acl(handle, directory=True)
    assert sddl(canary) == old_acl
    _assert_preserved(canary, before)


def test_detached_journal_does_not_interrupt_a_concurrent_open(tmp_path, monkeypatch):
    local = LocalBacklinkDatabase(tmp_path)
    journal = local.db_path.with_name(local.db_path.name + "-journal")
    journal.write_bytes(b"")
    kernel = backlink_win32._kernel()
    original = kernel.CreateFileW
    original_resolve = Path.resolve
    removed = []

    def remove_after_shared_open(path, *args):
        handle = original(path, *args)
        if path == str(journal) and not removed and handle != backlink_win32._INVALID_HANDLE:
            journal.unlink()
            removed.append(True)
        return handle

    def resolve_stable_paths(path, *args, **kwargs):
        if sys._getframe(1).f_code.co_name == "_path_identity":
            assert path != journal, "Only the parent of an ephemeral journal may be resolved"
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(kernel, "CreateFileW", remove_after_shared_open)
    monkeypatch.setattr(Path, "resolve", resolve_stable_paths)
    assert local.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert removed == [True] and not journal.exists()


def test_concurrent_import_and_backup_restore_during_wal(tmp_path):
    source_root = tmp_path / "source"
    restore_root = tmp_path / "restore"
    source_root.mkdir()
    restore_root.mkdir()
    source = LocalBacklinkDatabase(source_root)
    restored = LocalBacklinkDatabase(restore_root)
    engine = BacklinkDiscovery(local_db=source)
    raw = f"source_url,target_url\nhttps://garage.example/guide,{CAMERA}\n".encode()
    ready = Event()

    def ingest():
        assert ready.wait(10)
        return engine.import_backlinks("camera", CAMERA, CSVBacklinkProvider(raw), snapshot="2026-11-28")

    with source.connect() as saved, ThreadPoolExecutor(max_workers=1) as pool:
        assert saved.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        saved.execute("BEGIN IMMEDIATE")
        saved.execute("CREATE TABLE wal_probe(value TEXT)")
        saved.commit()
        baseline = engine.import_backlinks("baseline", CAMERA, CSVBacklinkProvider(raw), snapshot="2026-11-28")
        assert all(source.db_path.with_name(source.db_path.name + suffix).exists() for suffix in ("-wal", "-shm"))
        pending = pool.submit(ingest)
        with restored.connect() as destination:
            ready.set()
            saved.backup(destination)
        assert pending.result(timeout=10)["status"] == "READY"
    restored_engine = BacklinkDiscovery(local_db=LocalBacklinkDatabase(restore_root))
    assert restored_engine.opportunities(baseline["id"]) == engine.opportunities(baseline["id"])
    assert restored_engine.db.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert restored_engine.db.fetch_all("PRAGMA foreign_key_check") == []
    assert not [p for p in tmp_path.rglob("*") if p.is_file()
                and p.parent not in (source.backlink_root, restored.backlink_root)]

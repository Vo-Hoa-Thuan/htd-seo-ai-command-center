"""Bounded, offline recovery checks. Never loads the project's .env or live DB.

Usage: python scripts/recovery_verify.py --timeout 60 -- --collect-only -q
       python scripts/recovery_verify.py --timeout 300 -- -q tests
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def isolated_pytest_args(args: list[str], session_dir: Path) -> list[str]:
    # pytest may recursively clear --basetemp. Never accept an outside path,
    # and never reuse the shared pytest-of-<user> directory or its stale ACLs.
    if any(value == "--basetemp" or value.startswith("--basetemp=") for value in args):
        raise ValueError("basetemp is managed by the isolated test runner")
    return [*args, f"--basetemp={session_dir / 'pytest'}"]


def synthetic_migration(workspace: Path) -> None:
    import sqlite3

    from core.db import DatabaseManager
    from core.models import DDL_STATEMENTS

    legacy = workspace / "legacy-fixture.db"
    target = workspace / "migration-copy.db"
    with closing(sqlite3.connect(legacy)) as conn:
        conn.execute(DDL_STATEMENTS["content_master"])
        conn.execute("""INSERT INTO content_master
                     (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,
                      priority,source_file,source_sheet,source_row)
                     VALUES (1,'fixture','fixture','fixture','fixture','fixture','1','fixture','fixture',1)""")
        conn.commit()
        with closing(sqlite3.connect(target)) as out:
            conn.backup(out)
    manager = DatabaseManager(target)
    original = manager.fetch_one("SELECT * FROM content_master")
    manager.init_db()
    manager.init_db()
    assert manager.fetch_all("SELECT * FROM content_master") == [original]
    assert manager.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert not manager.fetch_all("PRAGMA foreign_key_check")
    print("PASS: synthetic legacy SQLite migration, preservation and idempotent bootstrap")


def child(args: list[str]) -> int:
    sys.path.insert(0, str(ROOT))
    from scripts.offline_guard import activate

    with tempfile.TemporaryDirectory(prefix="htd_recovery_") as tmp:
        workspace = activate(ROOT, tmp)
        try:
            if args == ["--static"]:
                import importlib

                files = [ROOT / "app.py", ROOT / "sitecustomize.py"]
                for folder in ("core", "connectors", "services", "pages", "ui", "tests", "scripts"):
                    files.extend((ROOT / folder).rglob("*.py"))
                for path in files:
                    compile(path.read_text(encoding="utf-8-sig"), str(path), "exec")
                for folder in ("core", "connectors", "services", "ui"):
                    for path in (ROOT / folder).glob("*.py"):
                        importlib.import_module(f"{folder}.{path.stem}")
                print(f"PASS: syntax ({len(files)} files) and core/connector/service/UI imports")
                return 0
            if args == ["--migration"]:
                synthetic_migration(workspace)
                return 0
            # Host addopts cannot choose paths outside this child session.
            os.environ.pop("PYTEST_ADDOPTS", None)
            os.environ["PYTEST_DEBUG_TEMPROOT"] = tmp
            os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
            import pytest

            return pytest.main(isolated_pytest_args(args, workspace))
        finally:
            logging.shutdown()


def bounded(args: list[str], timeout: float) -> int:
    started = time.monotonic()
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--child", *args],
                               cwd=ROOT, **options)
    try:
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           timeout=15, capture_output=True, check=False)
        else:
            os.killpg(process.pid, signal.SIGKILL)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
        print(f"TIMEOUT | {time.monotonic()-started:.2f}s | process tree stopped", flush=True)
        return 124


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        raise SystemExit(child(sys.argv[2:]))
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    parsed = parser.parse_args()
    if not 0 < parsed.timeout <= 300:
        parser.error("timeout must be between 0 and 300 seconds")
    raise SystemExit(bounded(parsed.args[1:] if parsed.args[:1] == ["--"] else parsed.args, parsed.timeout))

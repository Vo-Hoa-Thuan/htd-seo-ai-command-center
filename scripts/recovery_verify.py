"""Bounded, offline recovery checks. Never loads the project's .env or live DB.

Usage: python scripts/recovery_verify.py --timeout 60 -- --collect-only -q
       python scripts/recovery_verify.py --timeout 300 -- -q tests
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, closing
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def isolated_pytest_args(args: list[str], session_dir: Path) -> list[str]:
    # pytest may recursively clear --basetemp. Never accept an outside path,
    # and never reuse the shared pytest-of-<user> directory or its stale ACLs.
    if any(value == "--basetemp" or value.startswith("--basetemp=") for value in args):
        raise ValueError("basetemp is managed by the isolated test runner")
    return [*args, f"--basetemp={session_dir / 'pytest'}"]


def child(args: list[str]) -> int:
    import socket
    import threading
    import ipaddress
    from unittest.mock import patch

    sys.path.insert(0, str(ROOT))
    def deny_network(*_args, **_kwargs):
        raise RuntimeError("OFFLINE_TEST: real network access is forbidden; inject a mock")

    # Windows asyncio builds its internal wakeup pipe using socketpair's loopback
    # fallback. Permit only that stdlib operation, never arbitrary HTTP/loopback.
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex
    original_socketpair = socket.socketpair
    internal = threading.local()
    def guarded_connect(sock, address):
        if getattr(internal, "socketpair", False) and isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
            return original_connect(sock, address)
        return deny_network()
    def guarded_connect_ex(sock, address):
        if getattr(internal, "socketpair", False) and isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
            return original_connect_ex(sock, address)
        return deny_network()
    def local_socketpair(*a, **kw):
        internal.socketpair = True
        try:
            return original_socketpair(*a, **kw)
        finally:
            internal.socketpair = False

    with tempfile.TemporaryDirectory(prefix="htd_recovery_") as tmp, ExitStack() as cleanup:
        cleanup.callback(logging.shutdown)
        os.environ.update(SQLITE_PATH=str(Path(tmp) / "isolated.db"), HTD_OFFLINE_TESTING="1", WRITER_PROVIDER="gemini", GROQ_FREE_REVIEW_MODE="false",
                          WP_READ_ONLY_MODE="true", ALLOW_AUTOPUBLISH="false",
                          WP_ALLOW_DIRECT_PUBLISH="false", WP_USERNAME="", WP_APP_PASSWORD="",
                          GEMINI_API_KEY="", QA_REVIEWER_API_KEY="", GROQ_API_KEY="", SERPAPI_API_KEY="", QA_REVIEWER_PROVIDER="gemini", QA_REVIEWER_MODEL="", SERP_PROVIDER="custom", AUTONOMOUS_MODE="false", ALLOW_HUMAN_APPROVED_WP_DRAFTS="false", GA4_PROPERTY_ID="", APP_SECRET_KEY="",
                          GOOGLE_OAUTH_TOKEN_FILE=str(Path(tmp) / "absent-token.enc"),
                          GOOGLE_OAUTH_CLIENT_SECRETS_FILE=str(Path(tmp) / "absent-client.json"))
        os.environ["HTD_MANUAL_REVIEW_ONLY"] = "false"
        os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(tmp) / "isolated.db")
        from offline_guard import install
        install(ROOT)
        with patch("dotenv.load_dotenv", return_value=False):
            from core.config import settings
        settings.logs_dir = Path(tmp) / "logs"
        settings.exports_dir = Path(tmp) / "exports"
        settings.secrets_dir = Path(tmp) / "secrets"
        with patch.object(socket.socket, "connect", guarded_connect), \
             patch.object(socket.socket, "connect_ex", guarded_connect_ex), \
             patch.object(socket, "socketpair", local_socketpair), \
             patch.object(socket, "getaddrinfo", deny_network):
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
                import sqlite3
                from core.db import DatabaseManager
                checkpoint = ROOT / "data/backups/recovery_20261106_082506/htd_seo.db"
                target = Path(tmp) / "migration-copy.db"
                with closing(sqlite3.connect(checkpoint.as_uri() + '?mode=ro', uri=True)) as source, closing(sqlite3.connect(target)) as out:
                    source.backup(out)
                manager = DatabaseManager(target)
                counts = {table: manager.fetch_one(f'SELECT COUNT(*) AS n FROM {table}')["n"]
                          for table in ("content_master", "products", "product_facts", "seo_tasks", "article_drafts", "article_versions")}
                manager.init_db()
                manager.init_db()
                for table, count in counts.items():
                    assert manager.fetch_one(f'SELECT COUNT(*) AS n FROM {table}')["n"] == count
                assert manager.fetch_one('PRAGMA integrity_check')["integrity_check"] == 'ok'
                print("PASS: two idempotent initializations on a private SQLite copy; protected row counts unchanged")
                return 0
            import pytest
            # Host addopts can select an external output/basetemp path. Keep
            # temporary fixture data inside this child session instead.
            os.environ.pop("PYTEST_ADDOPTS", None)
            os.environ["PYTEST_DEBUG_TEMPROOT"] = tmp
            return pytest.main(isolated_pytest_args(args, Path(tmp)))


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

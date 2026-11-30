"""Isolate test configuration, protected paths and Python socket I/O."""
import atexit
import ipaddress
import logging
import os
import socket
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import unquote, urlsplit

_installed = set()
_network_installed = False
_implicit_workspace = None
_workspaces = set()


def install(root):
    root = Path(root).resolve()
    if str(root) in _installed:
        return
    protected = {root / '.env', root / 'data' / 'htd_seo.db'}
    secrets = root / 'secrets'
    backups = root / 'data' / 'backups'
    sidecars = {root / 'data' / f'htd_seo.db{suffix}' for suffix in ('-wal', '-shm', '-journal')}

    def is_protected(value):
        if isinstance(value, int) or value is None:
            return False
        try:
            raw = os.fsdecode(value)
            if raw.startswith('file:'):
                raw = unquote(urlsplit(raw).path)
                if os.name == 'nt' and len(raw) > 2 and raw[0] == '/' and raw[2] == ':':
                    raw = raw[1:]
            given = Path(os.path.abspath(raw))
            path = given.resolve()
        except (TypeError, ValueError, OSError):
            return False
        return any(candidate in protected or candidate in sidecars or candidate in {secrets, backups}
                   or secrets in candidate.parents or backups in candidate.parents
                   for candidate in (given, path))

    def audit(event, args):
        indices = {'htd.offline_guard.path': (0,), 'open': (0,), 'sqlite3.connect': (0,), 'os.remove': (0,),
                   'os.rename': (0, 1), 'os.link': (0, 1), 'os.symlink': (0, 1)}.get(event, ())
        if any(is_protected(args[i]) for i in indices if len(args) > i):
            raise PermissionError('OFFLINE_TEST: production database and credentials are protected')

    sys.addaudithook(audit)
    _installed.add(str(root))
    _block_network()


def _block_network():
    global _network_installed
    if _network_installed:
        return
    # Windows uses loopback TCP for asyncio's internal wake-up socketpair.
    internal = threading.local()
    original_socketpair = socket.socketpair
    blocked = {
        "socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
        "socket.gethostbyaddr", "socket.getnameinfo", "socket.sendto", "socket.sendmsg",
    }

    def audit(event, args):
        if event not in blocked:
            return
        if event == "socket.connect" and getattr(internal, "active", False):
            address = args[1]
            if isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
                return
        raise RuntimeError("OFFLINE_TEST: real network access is forbidden; inject a mock")

    def local_socketpair(*args, **kwargs):
        previous = getattr(internal, "active", False)
        internal.active = True
        try:
            return original_socketpair(*args, **kwargs)
        finally:
            internal.active = previous

    sys.addaudithook(audit)
    socket.socketpair = local_socketpair
    _network_installed = True


def network_isolated():
    if _network_installed:
        try:
            sys.audit("socket.getaddrinfo", "fixture.invalid", 0, 0, 0, 0)
        except RuntimeError as exc:
            return str(exc).startswith("OFFLINE_TEST:")
    return False


def activate(root, workspace=None):
    """Run before app imports, with a private workspace inherited by test children."""
    global _implicit_workspace
    install(root)
    # Synthetic audit events verify both hooks before any application import.
    try:
        sys.audit("htd.offline_guard.path", str(Path(root) / ".env"))
    except PermissionError as exc:
        if not str(exc).startswith("OFFLINE_TEST:"):
            raise
    else:
        raise RuntimeError("OFFLINE_TEST: protected file guard unavailable")
    if not network_isolated():
        raise RuntimeError("OFFLINE_TEST: network guard unavailable")
    if workspace is None:
        inherited = os.environ.get("HTD_TEST_WORKSPACE", "")
        if inherited in _workspaces and Path(inherited).is_dir():
            os.environ["HTD_OFFLINE_TESTING"] = "1"
            return Path(inherited)
        # Spawned processes and ambient environment values get a new private workspace.
        _implicit_workspace = tempfile.TemporaryDirectory(prefix="htd_pytest_")
        atexit.register(logging.shutdown)
        workspace = _implicit_workspace.name
    workspace = Path(workspace).resolve()
    _workspaces.add(str(workspace))
    database = workspace / "isolated.db"
    os.environ.update(
        HTD_OFFLINE_TESTING="1", HTD_TEST_ISOLATION="1", HTD_TEST_WORKSPACE=str(workspace),
        SQLITE_PATH=str(database), DATABASE_URL="sqlite:///" + database.as_posix(),
        GOOGLE_OAUTH_CLIENT_SECRETS_FILE=str(workspace / "absent-client.json"),
        GOOGLE_OAUTH_TOKEN_FILE=str(workspace / "absent-token.enc"),
        GOOGLE_APPLICATION_CREDENTIALS=str(workspace / "absent-google.json"),
        WP_READ_ONLY_MODE="true", WP_ALLOW_DIRECT_PUBLISH="false", ALLOW_AUTOPUBLISH="false",
        ALLOW_AUTO_OUTREACH="false", ALLOW_EXTERNAL_CRAWL="false", ALLOW_PAID_API="false",
        ALLOW_HUMAN_APPROVED_WP_DRAFTS="false", ALLOW_SEND_GSC_GA4_TO_AI="false", AUTONOMOUS_MODE="false",
        HTD_BACKLINK_LOCAL_PERSISTENT="0", HTD_BACKLINK_ENABLE_OLLAMA="0", HTD_BACKLINK_MOCK_REVIEWER="0",
        HTD_MANUAL_REVIEW_ONLY="false", WRITER_PROVIDER="gemini", GROQ_FREE_REVIEW_MODE="false",
        SERP_PROVIDER="custom", QA_REVIEWER_PROVIDER="gemini", QA_REVIEWER_MODEL="",
        WP_USERNAME="", WP_APP_PASSWORD="", GEMINI_API_KEY="", GOOGLE_API_KEY="", QA_REVIEWER_API_KEY="",
        GROQ_API_KEY="", SERPAPI_API_KEY="", PAGESPEED_API_KEY="", APP_SECRET_KEY="", GA4_PROPERTY_ID="",
    )
    return workspace

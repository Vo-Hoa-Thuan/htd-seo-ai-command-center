"""Local-only persistent SQLite store for the backlink module."""
import os
import sqlite3
import stat
import tempfile
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

from core import backlink_win32
from core.backlink_campaign_schema import install_campaign_schema
from core.backlink_editorial_schema import install_editorial_schema
from core.backlink_pilot_schema import install_pilot_schema
from core.backlink_schema import SCHEMA_VERSION, apply_schema
from core.config import BASE_DIR, settings
from core.db import DatabaseManager, db_manager
from core.models import DDL_STATEMENTS

APPLICATION_ID = 0x4854424C  # HTBL
SIDECARS = ("-journal", "-wal", "-shm")


def _absolute(value):
    raw = os.fspath(value)
    if (
        not raw.strip() or raw.startswith(("\\\\", "//", "file:", ":memory:"))
        or any(ord(char) < 32 or char in '<>"|?*#' for char in raw)
    ):
        raise ValueError("BACKLINK_DB_CONFIGURATION_UNSAFE")
    drive, tail = os.path.splitdrive(raw)
    if ":" in tail or (drive and not os.path.isabs(raw)):
        raise ValueError("BACKLINK_DB_CONFIGURATION_UNSAFE")
    absolute = Path(os.path.abspath(raw))
    if os.name == "nt" and any(part.endswith((" ", ".")) for part in absolute.parts[1:]):
        raise ValueError("BACKLINK_DB_CONFIGURATION_UNSAFE")
    return absolute


def _sqlite_url_path(url):
    prefix = next((p for p in ("sqlite:///", "sqlite+pysqlite:///") if url.startswith(p)), None)
    if not prefix or "%" in url:
        raise ValueError("BACKLINK_DB_CONFIGURATION_UNSAFE")
    return url[len(prefix):]


def _path_identity(path, *, follow_leaf=True):
    absolute = _absolute(path)
    if follow_leaf:
        canonical = _absolute(absolute.resolve(strict=False))
    else:
        # Resolving a live sidecar can return an NTFS deleted-object name
        # during VFS cleanup. The managed parent is stable; inspect the leaf
        # itself without following it. The guard below rejects reparse points.
        canonical = _absolute(absolute.parent.resolve(strict=False)) / absolute.name
    try:
        meta = canonical.stat(follow_symlinks=follow_leaf)
    except FileNotFoundError:
        identity = None
    else:
        if follow_leaf and not stat.S_ISREG(meta.st_mode):
            raise ValueError("BACKLINK_DB_CONFIGURATION_UNSAFE")
        identity = (meta.st_dev, meta.st_ino) if meta.st_ino else None
    return {os.path.normcase(str(absolute)), os.path.normcase(str(canonical))}, identity


def _protect_application_db(candidate, workspace):
    """Compare configuration and file metadata only. Never open the application DB."""
    try:
        configured = [settings.sqlite_path, db_manager.db_path,
                      BASE_DIR / "data" / "htd_seo.db", workspace / "data" / "htd_seo.db",
                      _sqlite_url_path(settings.database_url)]
        if "SQLITE_PATH" in os.environ:
            configured.append(os.environ["SQLITE_PATH"])
        if "DATABASE_URL" in os.environ:
            configured.append(_sqlite_url_path(os.environ["DATABASE_URL"]))
        # The Backlink DB and each SQLite sidecar must be disjoint from the
        # configured application DB and from its sidecars.
        local = [_path_identity(candidate)]
        local.extend(
            _path_identity(candidate.with_name(candidate.name + suffix), follow_leaf=False)
            for suffix in SIDECARS
        )
        for value in configured:
            primary = _absolute(value)
            for suffix in ("", *SIDECARS):
                names, identity = _path_identity(primary.with_name(primary.name + suffix))
                if any(names & local_names or (identity and identity == local_id) for local_names, local_id in local):
                    raise PermissionError("BACKLINK_DB_PATH_COLLISION")
    except PermissionError as exc:
        if str(exc) == "BACKLINK_DB_PATH_COLLISION":
            raise
        raise PermissionError("BACKLINK_DB_CONFIGURATION_UNSAFE") from None
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
        raise PermissionError("BACKLINK_DB_CONFIGURATION_UNSAFE") from None


def _check_path(path: Path, *, directory=False, optional=False):
    try:
        meta = path.lstat()
    except FileNotFoundError:
        if optional:
            return
        raise
    if (
        stat.S_ISLNK(meta.st_mode)
        or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (not stat.S_ISDIR(meta.st_mode) if directory else
            (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1))
    ):
        raise PermissionError("BACKLINK_UNSAFE_LOCAL_PATH")


def guard_fixture_path(path):
    candidate = _absolute(path)
    if not candidate.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()):
        raise PermissionError("BACKLINK_FIXTURE_PATH_REQUIRED")
    _protect_application_db(candidate, BASE_DIR)
    for folder in reversed(candidate.parents):
        _check_path(folder, directory=True)
    _check_path(candidate, optional=True)
    for suffix in SIDECARS:
        _check_path(candidate.with_name(candidate.name + suffix), optional=True)


def _require_local_storage(path):
    if os.name != "nt":
        raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)
    try:
        backlink_win32.require_ntfs(path.anchor)
    except (OSError, AttributeError):
        raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED) from None


@contextmanager
def _hold_managed_root(path, *, bootstrap=False):
    with backlink_win32.pin(path, directory=True) as (handle, expected):
        if backlink_win32.private_acl(handle, directory=True):
            yield
            return
    if not bootstrap:
        raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)
    with backlink_win32.pin(path, directory=True, maximum=True) as (handle, identity):
        if identity != expected:
            raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)
        backlink_win32.private_acl(handle, directory=True, repair=True)
    with backlink_win32.pin(path, directory=True) as (handle, identity):
        if identity != expected or not backlink_win32.private_acl(handle, directory=True):
            raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)
        yield


@contextmanager
def hold_fixture_path(path):
    """Keep the temporary fixture path stable during bootstrap or migration."""
    guard_fixture_path(path)
    if os.name != "nt":
        yield
        return
    candidate = _absolute(path)
    _require_local_storage(candidate)
    with ExitStack() as pins:
        for folder in reversed(candidate.parents):
            pins.enter_context(backlink_win32.pin(folder, directory=True))
        guard_fixture_path(candidate)
        pins.enter_context(backlink_win32.pin(candidate, create=True))
        guard_fixture_path(candidate)
        yield


class LocalBacklinkDatabase(DatabaseManager):
    """Open only the dedicated workspace database and its SQLite sidecars."""

    def _set_workspace(self, workspace):
        self.workspace = _absolute(workspace)
        self.data_root = self.workspace / "data"
        self.backlink_root = self.data_root / "backlink_local"
        self._local_path = self.backlink_root / "backlinks.sqlite3"

    def __init__(self, workspace: Path = BASE_DIR):
        self._set_workspace(workspace)
        with self._hold_paths(create=True):
            super().__init__(self._local_path)
            with super().connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                application = conn.execute("PRAGMA application_id").fetchone()[0]
                if application == 0:
                    if (conn.execute("PRAGMA user_version").fetchone()[0]
                        or conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()):
                        raise PermissionError("BACKLINK_FOREIGN_DATABASE")
                    apply_schema(conn)
                    conn.execute(DDL_STATEMENTS["audit_logs"])
                    conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                else:
                    if application == APPLICATION_ID and conn.execute("PRAGMA user_version").fetchone()[0] == 1:
                        apply_schema(conn)
                    self._check_identity(conn)
                install_editorial_schema(conn)
                install_campaign_schema(conn)
                install_pilot_schema(conn)

    @contextmanager
    def _hold_paths(self, *, create=False, read_only=False):
        _require_local_storage(self.workspace)
        _protect_application_db(self._local_path, self.workspace)
        with ExitStack() as pins:
            for folder in (*reversed(self.workspace.parents), self.workspace, self.data_root):
                if create and folder == self.data_root:
                    _check_path(folder, directory=True, optional=True)
                    folder.mkdir(mode=0o700, exist_ok=True)
                pins.enter_context(backlink_win32.pin(folder, directory=True))
            if create:
                backlink_win32.create_private_directory(self.backlink_root)
            self._check_files(optional=create)
            _protect_application_db(self._local_path, self.workspace)
            pins.enter_context(_hold_managed_root(self.backlink_root, bootstrap=create))
            access = {"deny_write": True} if read_only else {"secure_acl": True}
            handle, identity = pins.enter_context(backlink_win32.pin(self._local_path, create=create, **access))
            meta = self._local_path.stat()
            if (meta.st_dev, meta.st_ino) != identity:
                raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)
            _protect_application_db(self._local_path, self.workspace)
            if not backlink_win32.private_acl(handle, repair=create):
                raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)
            for suffix in SIDECARS:
                path = self._local_path.with_name(self._local_path.name + suffix)
                if read_only:
                    # Immutable SQLite ignores journals; no writer or sidecar may exist.
                    if os.path.lexists(path):
                        raise PermissionError("BACKLINK_READ_SNAPSHOT_BUSY")
                    continue
                with backlink_win32.pin(path, secure_acl=True, sidecar=True) as sidecar:
                    if sidecar is not None:
                        _protect_application_db(self._local_path, self.workspace)
                        if not backlink_win32.private_acl(sidecar[0], repair=create):
                            raise PermissionError(backlink_win32.STORAGE_ISOLATION_BLOCKED)
            yield

    def _check_files(self, *, optional=False):
        _check_path(self._local_path, optional=optional)
        for suffix in SIDECARS:
            _check_path(self._local_path.with_name(self._local_path.name + suffix), optional=True)

    def _resolve_active_db_path(self):
        if self.db_path != self._local_path:
            raise PermissionError("BACKLINK_UNSAFE_LOCAL_PATH")
        for folder in reversed(self._local_path.parents):
            _check_path(folder, directory=True)
        self._check_files()
        _protect_application_db(self._local_path, self.workspace)
        return self._local_path

    @staticmethod
    def _check_identity(conn):
        if conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise PermissionError("BACKLINK_FOREIGN_DATABASE")
        if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("BACKLINK_SCHEMA_UNSUPPORTED")

    @contextmanager
    def connect(self, write=True):
        with self._hold_paths(), super().connect(write) as conn:
            self._check_identity(conn)
            yield conn

    @classmethod
    @contextmanager
    def read_existing(cls, workspace):
        """Read a quiescent store while holding NTFS read-only pins; never bootstrap."""
        reader = cls.__new__(cls)
        reader._set_workspace(workspace)
        with reader._hold_paths(read_only=True), closing(sqlite3.connect(
                reader._local_path.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            cls._check_identity(conn)
            yield conn, reader._local_path.stat()

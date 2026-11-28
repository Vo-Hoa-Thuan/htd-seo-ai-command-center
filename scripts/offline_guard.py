"""A test child must not open the operator's DB or credentials, even on reload."""
import os
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

_installed = set()


def install(root):
    root = Path(root).resolve()
    if str(root) in _installed:
        return
    protected = {root / '.env', root / 'data' / 'htd_seo.db'}
    secrets = root / 'secrets'

    def is_protected(value):
        if isinstance(value, int) or value is None:
            return False
        try:
            raw = os.fsdecode(value)
            if raw.startswith('file:'):
                raw = unquote(urlsplit(raw).path)
                if os.name == 'nt' and len(raw) > 2 and raw[0] == '/' and raw[2] == ':':
                    raw = raw[1:]
            path = Path(raw).resolve()
        except (TypeError, ValueError, OSError):
            return False
        return path in protected or path == secrets or secrets in path.parents or str(path) in {str(root / 'data' / 'htd_seo.db') + '-wal', str(root / 'data' / 'htd_seo.db') + '-shm', str(root / 'data' / 'htd_seo.db') + '-journal'}

    def audit(event, args):
        indices = {'open': (0,), 'sqlite3.connect': (0,), 'os.remove': (0,),
                   'os.rename': (0, 1), 'os.link': (0, 1), 'os.symlink': (0, 1)}.get(event, ())
        if any(is_protected(args[i]) for i in indices if len(args) > i):
            raise PermissionError('OFFLINE_TEST: production database and credentials are protected')

    sys.addaudithook(audit)
    _installed.add(str(root))

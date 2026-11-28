"""Startup inspection must preserve the DB and never reveal configuration secrets."""
from hashlib import sha256
from pathlib import Path
import sqlite3

from scripts.check_operations import inspect


def fixture(root, schema=True):
    (root/'core').mkdir()
    (root/'data').mkdir()
    (root/'core/models.py').write_text("REQUIRED_TABLES: list[str] = ['business']", encoding='utf-8')
    (root/'.env').write_text('HTD_MANUAL_REVIEW_ONLY=true\nWP_READ_ONLY_MODE=true\nALLOW_AUTOPUBLISH=false\nWP_ALLOW_DIRECT_PUBLISH=false\nALLOW_HUMAN_APPROVED_WP_DRAFTS=false\nGROQ_API_KEY=private-not-in-report\n', encoding='utf-8')
    with sqlite3.connect(root/'data/htd_seo.db') as conn:
        conn.execute('CREATE TABLE ' + ('business' if schema else 'unrelated') + ' (value TEXT)')


def test_preflight_is_read_only_and_does_not_claim_live_acceptance(tmp_path):
    fixture(tmp_path)
    database = tmp_path/'data/htd_seo.db'
    before = sha256(database.read_bytes()).hexdigest()
    report = inspect(tmp_path)
    assert report['ready_to_open']
    assert report['external_connections_verified'] is False
    assert report['article_qa_verified'] is False
    assert 'private-not-in-report' not in str(report)
    assert sha256(database.read_bytes()).hexdigest() == before


def test_preflight_missing_schema_blocks_without_migrating(tmp_path):
    fixture(tmp_path, schema=False)
    report = inspect(tmp_path)
    assert not report['ready_to_open'] and report['missing_tables'] == ['business']
    with sqlite3.connect(tmp_path/'data/htd_seo.db') as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='business'").fetchone()


def test_preflight_rejects_remote_writes_and_active_wal(tmp_path):
    fixture(tmp_path)
    env = tmp_path/'.env'
    env.write_text(env.read_text().replace('ALLOW_AUTOPUBLISH=false', 'ALLOW_AUTOPUBLISH=true'))
    assert 'MANUAL_EXPORT_PROFILE_NOT_CONFIGURED' in inspect(tmp_path)['errors']
    Path(str(tmp_path/'data/htd_seo.db')+'-wal').write_bytes(b'active writer sentinel')
    report = inspect(tmp_path)
    assert not report['ready_to_open']
    assert 'DATABASE_WAL_PRESENT_STOP_WRITERS_BEFORE_STARTUP_CHECK' in report['errors']


def test_windows_app_entry_uses_selector_only_for_its_server_process(monkeypatch):
    import asyncio
    import sys
    from streamlit.web import cli
    from scripts.run_app import main, ROOT
    previous_policy = asyncio.get_event_loop_policy()
    previous_argv = sys.argv[:]
    policies, calls = [], []
    monkeypatch.setattr(asyncio, 'set_event_loop_policy', policies.append)
    monkeypatch.setattr(cli, 'main', lambda: calls.append(sys.argv[:]))
    main(['--server.address', '127.0.0.1'])
    assert calls == [['streamlit', 'run', str(ROOT/'app.py'), '--server.address', '127.0.0.1']]
    if sys.platform == 'win32':
        assert isinstance(policies[0], asyncio.WindowsSelectorEventLoopPolicy)
    assert policies[-1] is previous_policy and sys.argv == previous_argv

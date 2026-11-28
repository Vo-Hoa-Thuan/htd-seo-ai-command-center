"""Test 6: GSC & GA4 Connectors (Mocked ingest, Auth error handling, Empty dataset, Canonical URL Join)."""
import tempfile
import unittest
from pathlib import Path

from connectors.ga4 import GA4Connector
from connectors.gsc import GSCConnector
from core.config import settings
from core.db import DatabaseManager


def test_desktop_oauth_import_browser_flow_and_encrypted_save(tmp_path):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from cryptography.fernet import Fernet
    from connectors.google_oauth import GoogleOAuthDesktopManager, READONLY_SCOPES

    client = tmp_path / 'client.json'
    client.write_text('{}', encoding='utf-8')
    token_file = tmp_path / 'token.enc'
    manager = GoogleOAuthDesktopManager(client, token_file, Fernet.generate_key().decode())
    flow = MagicMock()
    flow.run_local_server.return_value = SimpleNamespace(
        token='mock-access-only', refresh_token='mock-refresh-only',
        token_uri='https://oauth2.googleapis.com/token', client_id='mock-client',
        client_secret='mock-secret', scopes=READONLY_SCOPES,
        expiry=datetime(2026, 11, 9, tzinfo=timezone.utc))
    # Patch the library factory, so a missing import in the production module
    # still fails exactly as the real Cấp quyền OAuth button did.
    with patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file', return_value=flow) as factory:
        result = manager.run_desktop_oauth_flow()
    factory.assert_called_once_with(str(client), scopes=READONLY_SCOPES)
    options = flow.run_local_server.call_args.kwargs
    assert options['host'] == '127.0.0.1'
    assert options['port'] == 0
    assert options['open_browser'] is True
    assert options['timeout_seconds'] == 180
    assert options['prompt'] == 'consent'
    flow.authorization_url.assert_not_called()  # No second OAuth state.
    assert result['status'] == 'SUCCESS'
    assert manager._get_store().load_token()['refresh_token'] == 'mock-refresh-only'
    assert b'mock-refresh-only' not in token_file.read_bytes()
    assert READONLY_SCOPES == [
        'https://www.googleapis.com/auth/webmasters.readonly',
        'https://www.googleapis.com/auth/analytics.readonly',
    ]


def test_desktop_oauth_timeout_preserves_existing_token(tmp_path):
    from unittest.mock import MagicMock, patch
    import pytest
    from cryptography.fernet import Fernet
    from connectors.google_oauth import GoogleOAuthDesktopManager

    client = tmp_path / 'client.json'
    client.write_text('{}', encoding='utf-8')
    manager = GoogleOAuthDesktopManager(client, tmp_path / 'token.enc', Fernet.generate_key().decode())
    manager._get_store().save_token({'refresh_token': 'previous-mock-token'})
    before = manager.token_file.read_bytes()
    flow = MagicMock()
    flow.run_local_server.side_effect = TimeoutError('mock OAuth timeout')
    with patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file', return_value=flow), pytest.raises(TimeoutError):
        manager.run_desktop_oauth_flow()
    assert manager.token_file.read_bytes() == before


def test_desktop_oauth_missing_client_does_not_launch_browser(tmp_path):
    from unittest.mock import patch
    import pytest
    from connectors.google_oauth import GoogleOAuthDesktopManager

    manager = GoogleOAuthDesktopManager(tmp_path / 'absent-client.json', tmp_path / 'token.enc')
    with patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file') as factory, pytest.raises(FileNotFoundError):
        manager.run_desktop_oauth_flow()
    factory.assert_not_called()
    assert not manager.token_file.exists()


def test_connections_oauth_button_uses_desktop_flow(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from cryptography.fernet import Fernet
    from streamlit.testing.v1 import AppTest
    from connectors.google_oauth import READONLY_SCOPES

    client = tmp_path / 'ui-client.json'
    client.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(settings, 'google_oauth_client_secrets_file', str(client))
    monkeypatch.setattr(settings, 'google_oauth_token_file', str(tmp_path / 'ui-token.enc'))
    monkeypatch.setattr(settings, 'app_secret_key', Fernet.generate_key().decode())
    flow = MagicMock()
    flow.run_local_server.return_value = SimpleNamespace(
        token='mock-access', refresh_token='mock-refresh', token_uri='',
        client_id='mock-id', client_secret='mock-secret', scopes=READONLY_SCOPES, expiry=None)
    with patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file', return_value=flow):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'pages/02_Connections.py')).run(timeout=10)
        next(b for b in app.button if 'Cấp quyền OAuth' in b.label).click().run(timeout=10)
    assert not app.exception
    assert not app.error
    assert any('Đã lưu token' in s.value for s in app.success)
    flow.run_local_server.assert_called_once()


class Test06GscGa4Connectors(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_06_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        self.gsc = GSCConnector(self.db)
        self.ga4 = GA4Connector(self.db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_gsc_ga4_mocked_and_canonical_join(self):
        # 1. Empty / unauthenticated live call returns graceful status without crashing
        res_auth = self.gsc.fetch_search_analytics("2026-10-01", "2026-10-28", mock_rows=None)
        self.assertIn(res_auth["status"], ("AUTH_REQUIRED", "ERROR"))

        # 2. Empty mock dataset returns 0 rows cleanly
        res_empty = self.gsc.fetch_search_analytics("2026-10-01", "2026-10-28", mock_rows=[])
        self.assertEqual(res_empty["rows_processed"], 0)

        # 3. Import DEMO CSVs and verify canonical path joining (strip query string on GA4 landingPagePlusQueryString)
        self.gsc.import_from_csv(settings.sample_data_dir / "demo_gsc_queries.csv", data_label="DEMO")
        self.ga4.import_from_csv(settings.sample_data_dir / "demo_ga4_landing.csv", data_label="DEMO")

        joined = self.ga4.get_joined_gsc_ga4_by_url()
        self.assertGreater(len(joined), 5)
        pricing_row = next(r for r in joined if "bang-gia-android-box-o-to-moi-nhat-2026" in r["page_url"])
        self.assertEqual(pricing_row["gsc_clicks"], 98)
        self.assertEqual(pricing_row["ga4_organic_sessions"], 115)
        self.assertEqual(pricing_row["gsc_label"], "DEMO")


if __name__ == "__main__":
    unittest.main()

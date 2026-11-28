import logging
from pathlib import Path
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from core.config import settings
from core.logging_utils import SecretRedactingFilter
from connectors.groq_llm import GroqReviewerConnector
from connectors.serpapi import SerpApiConnector


def test_new_credential_and_url_redaction(monkeypatch):
    monkeypatch.setattr(settings,'groq_api_key','gsk_mock_private_1234567890')
    monkeypatch.setattr(settings,'serpapi_api_key','mock-serp-private-1234567890')
    monkeypatch.setattr(settings,'qa_reviewer_api_key','mock-review-private-1234567890')
    message='gsk_mock_private_1234567890 mock-serp-private-1234567890 mock-review-private-1234567890 https://serpapi.com/search.json?api_key=another_secret&q=test'
    record=logging.LogRecord('test',logging.ERROR,'',0,message,(),None)
    assert SecretRedactingFilter().filter(record)
    assert all(s not in record.getMessage() for s in ('gsk_mock_private','mock-serp-private','mock-review-private','another_secret'))


def test_connections_render_without_api_and_probe_buttons_are_explicit(monkeypatch):
    monkeypatch.setattr(settings,'qa_reviewer_provider','groq')
    monkeypatch.setattr(settings,'groq_api_key','mock-groq-private-key')
    monkeypatch.setattr(settings,'serpapi_api_key','mock-serp-private-key')
    path=Path(__file__).resolve().parents[1]/'pages/02_Connections.py'
    with patch.object(GroqReviewerConnector,'test_connection',return_value=(True,'LIVE: model accessible')) as groq,patch.object(SerpApiConnector,'test_connection',return_value={'status':'SUCCESS','quota':{'total_searches_left':250}}) as serp:
        app=AppTest.from_file(str(path)).run(timeout=8)
        assert not app.exception
        groq.assert_not_called();serp.assert_not_called()
        next(b for b in app.button if 'Kiểm tra Groq' in b.label).click().run(timeout=8)
        assert not app.exception and groq.call_count==1
        serp.assert_not_called()
        next(b for b in app.button if 'Kiểm tra SerpApi' in b.label).click().run(timeout=8)
        assert not app.exception and serp.call_count==1
        rendered=str(app)
        assert 'mock-groq-private-key' not in rendered and 'mock-serp-private-key' not in rendered

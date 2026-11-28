"""Explicit writer selection; no automatic fallback to a paid provider."""
from core.config import settings
from connectors.gemini_llm import GeminiLLMConnector
from connectors.ollama_llm import OllamaLLMConnector


def make_writer(db, gemini_factory=GeminiLLMConnector):
    if settings.writer_provider == 'ollama':
        return OllamaLLMConnector(db)
    if settings.writer_provider == 'gemini':
        return gemini_factory(db)
    raise ValueError('WRITER_PROVIDER phải là gemini hoặc ollama.')


def local_writer(llm):
    return isinstance(llm, OllamaLLMConnector)


def verified_output(response):
    return response.get('status') in ('LIVE_GEMINI', 'LOCAL_OLLAMA') and isinstance(response.get('text'), str) and bool(response['text'].strip())


def writer_label():
    return 'Ollama local' if settings.writer_provider == 'ollama' else 'Gemini'

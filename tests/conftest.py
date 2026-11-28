"""Legacy suites explicitly exercise the optional, rule-based QA configuration.

New blocker suites use the production defaults (mandatory independent review).
This keeps transport/parser tests separate from tests of the mandatory AI gate.
"""
import re
import pytest


@pytest.fixture(autouse=True)
def legacy_optional_review_configuration(request, monkeypatch):
    match = re.match(r"test_(\d+)_", request.path.name)
    if match and int(match.group(1)) <= 20:
        from core.config import settings
        monkeypatch.setattr(settings, "qa_independent_review_required", False)
        monkeypatch.setattr(settings, "qa_independent_review_enabled", False)

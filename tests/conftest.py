"""Legacy suites explicitly exercise the optional, rule-based QA configuration.

New blocker suites use the production defaults (mandatory independent review).
This keeps transport/parser tests separate from tests of the mandatory AI gate.
"""
import re
from pathlib import Path

import pytest

from scripts.offline_guard import activate

_test_workspace = activate(Path(__file__).resolve().parents[1])


def pytest_configure(config):
    basetemp = _test_workspace / "pytest"
    if config.option.basetemp and Path(config.option.basetemp).resolve() != basetemp:
        raise pytest.UsageError("Offline tests use a private managed --basetemp.")
    config.option.basetemp = str(basetemp)


@pytest.fixture(scope="session")
def synthetic_legacy_samples(tmp_path_factory):
    from tests.fixtures.legacy_samples import build_samples
    return build_samples(tmp_path_factory.mktemp("synthetic-legacy-samples"))


@pytest.fixture(autouse=True)
def legacy_sample_directory(request, monkeypatch):
    modules = {1, 2, 3, 5, 8, 9, 10, 11, 12, 13, 14, 39}
    match = re.match(r"test_(\d+)_", request.path.name)
    if match and int(match.group(1)) in modules:
        from core.config import settings
        monkeypatch.setattr(settings, "sample_data_dir", request.getfixturevalue("synthetic_legacy_samples"))


@pytest.fixture(autouse=True)
def legacy_optional_review_configuration(request, monkeypatch):
    match = re.match(r"test_(\d+)_", request.path.name)
    if match and int(match.group(1)) <= 20:
        from core.config import settings
        monkeypatch.setattr(settings, "qa_independent_review_required", False)
        monkeypatch.setattr(settings, "qa_independent_review_enabled", False)

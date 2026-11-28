"""Regression controls for the user's offline test launcher; no live services."""
import importlib.util
import os
from pathlib import Path
import socket
import sys
import types

import pytest


@pytest.fixture
def runner(monkeypatch):
    source = Path(os.environ.get(
        "HTD_TEST_RUNNER_SOURCE",
        str(Path(__file__).resolve().parents[1] / "scripts" / "recovery_verify.py"),
    ))
    spec = importlib.util.spec_from_file_location("isolated_runner_under_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fake_config = types.ModuleType("core.config")
    fake_config.settings = types.SimpleNamespace()
    monkeypatch.setitem(sys.modules, "core.config", fake_config)
    # child() intentionally changes only its own process's environment. Restore
    # it here because these unit tests exercise that function in-process.
    saved_environment = os.environ.copy()
    saved_path = sys.path[:]
    yield module
    os.environ.clear()
    os.environ.update(saved_environment)
    sys.path[:] = saved_path


def capture_pytest(monkeypatch, records, exit_code=0):
    def fake_main(args):
        records.append({
            "args": list(args),
            "database": Path(os.environ["SQLITE_PATH"]),
            "addopts": os.environ.get("PYTEST_ADDOPTS"),
        })
        with pytest.raises(RuntimeError, match="OFFLINE_TEST"):
            socket.getaddrinfo("example.invalid", 443)
        return exit_code
    monkeypatch.setattr(pytest, "main", fake_main)


def test_child_uses_private_pytest_base(runner, monkeypatch, tmp_path):
    # A broken/shared temp root must never be accessed by the launched pytest.
    blocked_root = tmp_path / "blocked-shared-root"
    blocked_root.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(blocked_root))
    records = []
    capture_pytest(monkeypatch, records)
    assert runner.child(["-q", "fixture_probe.py"]) == 0
    values = [a.split("=", 1)[1] for a in records[0]["args"]
              if a.startswith("--basetemp=")]
    assert len(values) == 1, "pytest must get one private --basetemp"
    base = Path(values[0])
    assert base.parent == records[0]["database"].parent
    assert base.name == "pytest"
    assert not base.parent.exists(), "private session must be cleaned up"
    assert blocked_root.read_text(encoding="utf-8") == "not a directory"


def test_child_sessions_do_not_share_temp_paths(runner, monkeypatch):
    records = []
    capture_pytest(monkeypatch, records)
    assert runner.child(["-q"]) == 0
    assert runner.child(["-q"]) == 0
    assert records[0]["database"].parent != records[1]["database"].parent


@pytest.mark.parametrize("form", ["joined", "separate"])
def test_external_basetemp_is_rejected_without_touching_it(
    runner, monkeypatch, tmp_path, form,
):
    outside = tmp_path / "keep-existing-test-history"
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    records = []
    capture_pytest(monkeypatch, records)
    option = [f"--basetemp={outside}"] if form == "joined" else ["--basetemp", str(outside)]
    with pytest.raises(ValueError, match="basetemp"):
        runner.child(["-q", *option])
    assert records == []
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_external_addopts_cannot_override_private_run(runner, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "--basetemp=outside --junitxml=outside.xml")
    records = []
    capture_pytest(monkeypatch, records)
    assert runner.child(["-q"]) == 0
    assert records[0]["addopts"] is None


def test_pytest_arguments_and_failure_exit_are_preserved(runner, monkeypatch):
    records = []
    capture_pytest(monkeypatch, records, exit_code=7)
    args = ["-q", "fixture_probe.py", "-k", "selected", "--tb=short"]
    assert runner.child(args) == 7
    assert records[0]["args"][:len(args)] == args

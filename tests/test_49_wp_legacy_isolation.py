"""Legacy CMS isolation, without importing or executing either script file.

Only the new, AST-verified refusal function is evaluated in a private namespace.
The historical implementations and production entry points are never run.
"""
import ast
from pathlib import Path
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[1]
LEGACY = (
    'scripts/update_post_4529_perfect.py',
    'scripts/regenerate_draft_63.py',
)
MESSAGE = (
    'LEGACY_WORDPRESS_WRITE_DISABLED: use the protected WordPress draft '
    'workflow with valid QA and authorization.'
)


def verified_guard(path):
    """Prove the entire module has no import-time work or hidden write path."""
    tree = ast.parse((ROOT / path).read_text(encoding='utf-8'))
    assert len(tree.body) == 3
    doc, main, entry = tree.body
    assert isinstance(doc, ast.Expr) and isinstance(doc.value, ast.Constant)
    assert isinstance(doc.value.value, str)
    assert isinstance(main, ast.FunctionDef) and main.name == 'main'
    assert not main.decorator_list and not main.args.defaults
    assert not main.args.args and not main.args.kwonlyargs
    assert main.args.vararg is None and main.args.kwarg is None
    assert len(main.body) == 1 and isinstance(main.body[0], ast.Raise)
    assert main.body[0].cause is None
    error = main.body[0].exc
    assert isinstance(error, ast.Call) and isinstance(error.func, ast.Name)
    assert error.func.id == 'SystemExit' and not error.keywords
    assert len(error.args) == 1 and ast.literal_eval(error.args[0]) == MESSAGE
    assert isinstance(entry, ast.If) and not entry.orelse
    assert ast.dump(entry.test) == ast.dump(ast.parse('__name__ == "__main__"', mode='eval').body)
    assert len(entry.body) == 1
    assert ast.dump(entry.body[0]) == ast.dump(ast.parse('main()').body[0])
    return main


@pytest.mark.parametrize('path', LEGACY)
def test_import_and_cli_structure_cannot_initialize_or_write(path):
    verified_guard(path)


@pytest.mark.parametrize('path', LEGACY)
@pytest.mark.parametrize('flags', [('true', 'false'), ('false', 'true')])
def test_refusal_cannot_be_bypassed_by_write_flags(path, flags, monkeypatch, capsys):
    monkeypatch.setenv('WP_READ_ONLY_MODE', flags[0])
    monkeypatch.setenv('ALLOW_AUTOPUBLISH', flags[1])
    monkeypatch.setenv('WP_APP_PASSWORD', 'test-secret-must-not-be-logged')
    http, database, scheduler = Mock(), Mock(), Mock()
    namespace = {'requests': http, 'db_manager': database, 'scheduler': scheduler}
    # Execute only the verified, one-statement guard, never the script/module.
    guard = verified_guard(path)
    isolated = ast.fix_missing_locations(ast.Module(body=[guard], type_ignores=[]))
    exec(compile(isolated, '<verified-legacy-refusal-only>', 'exec'), namespace)
    with pytest.raises(SystemExit) as error:
        namespace['main']()
    assert error.value.code == MESSAGE
    assert 'test-secret' not in str(error.value)
    assert capsys.readouterr() == ('', '')
    assert http.mock_calls == database.mock_calls == scheduler.mock_calls == []


def test_docker_context_excludes_only_the_two_legacy_script_paths():
    rules = set((ROOT / '.dockerignore').read_text(encoding='utf-8').splitlines())
    assert set(LEGACY) <= rules
    assert not {'scripts', 'scripts/', 'scripts/*', '**/*.py', '*.py'} & rules
    assert not any(line.startswith('!') and 'scripts' in line for line in rules)
    # Keep the existing worker, launchers and valid maintenance scripts intact.
    for name in ('automation_worker.py', 'batch_runner.py', 'login_google.py', 'init_db.py'):
        assert (ROOT / 'scripts' / name).is_file()
        assert 'scripts/' + name not in rules


def test_docker_fails_closed_if_legacy_paths_reach_the_image():
    recipe = (ROOT / 'Dockerfile').read_text(encoding='utf-8')
    assert 'COPY scripts/ ./scripts/' in recipe
    first = 'RUN test ! -e /app/' + LEGACY[0]
    second = '&& test ! -e /app/' + LEGACY[1]
    assert first in recipe and second in recipe
    assert recipe.index('COPY scripts/') < recipe.index(first) < recipe.index('CMD [')
    assert 'COPY --exclude' not in recipe  # No newer BuildKit syntax requirement.


def test_release_packaging_still_excludes_both_legacy_entry_points():
    tree = ast.parse((ROOT / 'scripts/package_zip.py').read_text(encoding='utf-8'))
    excluded = next(ast.literal_eval(n.value) for n in tree.body
                    if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'EXCLUDE_EXACT_FILES'
                            for t in n.targets))
    assert {Path(p).name for p in LEGACY} <= excluded

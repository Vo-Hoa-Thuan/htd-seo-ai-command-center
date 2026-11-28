"""Read-only Windows startup checks. No app imports, migration or external API calls."""
import argparse
import ast
from contextlib import closing
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]


def inspect(root=ROOT):
    from dotenv import dotenv_values
    root = Path(root)
    config = dotenv_values(root / '.env', encoding='utf-8-sig', interpolate=False)
    flags = {key: str(config.get(key, default)).lower() == 'true' for key, default in {
        'HTD_MANUAL_REVIEW_ONLY': 'false', 'WP_READ_ONLY_MODE': 'true',
        'ALLOW_AUTOPUBLISH': 'false', 'WP_ALLOW_DIRECT_PUBLISH': 'false',
        'ALLOW_HUMAN_APPROVED_WP_DRAFTS': 'false'}.items()}
    errors = []
    if not (root / '.env').is_file():
        errors.append('MISSING_ENV_CONFIGURATION')
    if not flags['HTD_MANUAL_REVIEW_ONLY'] or not flags['WP_READ_ONLY_MODE'] or any(flags[k] for k in ('ALLOW_AUTOPUBLISH', 'WP_ALLOW_DIRECT_PUBLISH', 'ALLOW_HUMAN_APPROVED_WP_DRAFTS')):
        errors.append('MANUAL_EXPORT_PROFILE_NOT_CONFIGURED')
    database = Path(config.get('SQLITE_PATH') or root / 'data/htd_seo.db')
    if not database.is_absolute():
        database = root / database
    result = {'ready_to_open': False, 'scope': 'LOCAL_MANUAL_EXPORT', 'database': str(database.resolve()),
              'errors': errors, 'external_connections_verified': False, 'article_qa_verified': False}
    if not database.is_file():
        errors.append('DATABASE_NOT_FOUND')
        return result
    if Path(str(database) + '-wal').exists():
        errors.append('DATABASE_WAL_PRESENT_STOP_WRITERS_BEFORE_STARTUP_CHECK')
        return result
    tree = ast.parse((root / 'core/models.py').read_text(encoding='utf-8-sig'))
    required = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == 'REQUIRED_TABLES')
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as conn:
            existing = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            result['missing_tables'] = sorted(set(required) - existing)
            if result['missing_tables']:
                errors.append('DATABASE_SCHEMA_INCOMPLETE')
            if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or conn.execute('PRAGMA foreign_key_check').fetchone():
                errors.append('DATABASE_INTEGRITY_FAILED')
            if 'sync_watermarks' in existing:
                result['stored_data_through'] = {row[0]: row[1] for row in conn.execute("SELECT source,MAX(through_date) FROM sync_watermarks WHERE data_label='LIVE' GROUP BY source")}
            if 'automation_runtime' in existing:
                row = conn.execute('SELECT mode,scheduler_enabled FROM automation_runtime WHERE id=1').fetchone()
                result['saved_runtime_intent'] = list(row) if row else None
    except sqlite3.Error:
        errors.append('DATABASE_READ_FAILED')
    result['ready_to_open'] = not errors
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--startup', action='store_true', help='Return nonzero if the local manual profile cannot open safely')
    args = parser.parse_args()
    report = inspect()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(args.startup and not report['ready_to_open']))


if __name__ == '__main__':
    raise SystemExit(main())

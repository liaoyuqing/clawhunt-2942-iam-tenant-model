"""Record the AC evidence of this repository against a real PostgreSQL 16."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateTable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models import Base  # noqa: E402  (import after sys.path is ready)

OUT = ROOT / 'docs' / 'checks'
SCHEMA = os.environ.get('CHECK_SCHEMA', 'tenant_checks')


def url() -> str:
    value = os.environ.get('DATABASE_URL', '').strip()
    if not value:
        raise SystemExit('DATABASE_URL is not set')
    return value


def loggable_url() -> str:
    rendered = make_url(url()).render_as_string(hide_password=True)
    rendered = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "<db-host>", rendered)
    rendered = re.sub(r":\d{2,5}(?=/)", ":<db-port>", rendered)
    return re.sub(r"/(?P<db>[^/?]+)(?=$|\?)", "/<db-name>", rendered)
def connect(options: str | None = None):
    """Open a server connection straight from the configured URL."""
    conninfo = url().replace('+psycopg', '')
    extra = {'options': options} if options else {}
    return psycopg.connect(conninfo, autocommit=True, **extra)


def admin(sql: str) -> None:
    with connect() as conn:
        conn.execute(sql)


def run(*args: str) -> dict[str, object]:
    env = os.environ.copy()
    env['DATABASE_URL'] = url()
    env['APP_DB_SCHEMA'] = SCHEMA
    env['PYTHONPATH'] = str(ROOT)
    proc = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    tail = (proc.stdout + proc.stderr).replace(str(ROOT), '<repo>')
    return {'cmd': ' '.join(args), 'exit': proc.returncode, 'output': tail}


def sql(statement: str) -> str:
    with connect(options=f'-csearch_path={SCHEMA}') as conn:
        try:
            rows = conn.execute(statement).fetchall()
            return '\n'.join(str(r) for r in rows)
        except Exception as exc:  # noqa: BLE001 - evidence wants the raw error
            conn.rollback()
            return f'{type(exc).__name__}: {exc}'


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    results: dict[str, object] = {
        'recorded_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'database': loggable_url(),
        'schema': SCHEMA,
        'steps': {},
    }
    steps: dict[str, object] = {}

    admin(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    admin(f'CREATE SCHEMA "{SCHEMA}"')

    steps['upgrade_head'] = run('-m', 'alembic', 'upgrade', 'head')
    steps['current_after_upgrade'] = run('-m', 'alembic', 'current')
    steps['check_no_drift'] = run('-m', 'alembic', 'check')
    steps['downgrade_minus_one'] = run('-m', 'alembic', 'downgrade', '-1')
    steps['current_after_downgrade'] = run('-m', 'alembic', 'current')
    steps['upgrade_head_again'] = run('-m', 'alembic', 'upgrade', 'head')
    steps['seed_first_run'] = run('scripts/seed_tenant.py')
    steps['seed_second_run'] = run('scripts/seed_tenant.py')
    steps['seed_dry_run'] = run('scripts/seed_tenant.py', '--dry-run')

    # AC2 on the real server: the raw index refuses an active duplicate and
    # accepts the same code again once the old row is soft-deleted.
    org = uuid.uuid4()
    steps['ac2_duplicate_index'] = {
        'create_org': sql(
            f"INSERT INTO organizations (id, code, name) VALUES ('{org}', 'ac2-group', 'AC2') "
            "RETURNING code"
        ),
        'first_insert': sql(
            f"INSERT INTO sites (org_id, code, name) VALUES ('{org}', 'ac2-01', 'first') "
            "RETURNING code"
        ),
        'duplicate_insert': sql(
            f"INSERT INTO sites (org_id, code, name) VALUES ('{org}', 'ac2-01', 'second') "
            "RETURNING code"
        ),
        'soft_delete': sql(
            f"UPDATE sites SET deleted_at = now() WHERE org_id = '{org}' AND code = 'ac2-01' "
            "RETURNING code, deleted_at IS NOT NULL AS soft_deleted"
        ),
        'reuse_after_soft_delete': sql(
            f"INSERT INTO sites (org_id, code, name) VALUES ('{org}', 'ac2-01', 'third') "
            "RETURNING code"
        ),
        'live_rows_with_code': sql(
            "SELECT count(*) AS live_rows FROM sites "
            "WHERE code = 'ac2-01' AND deleted_at IS NULL"
        ),
    }

    steps['pytest'] = run('-m', 'pytest', '-p', 'no:warnings')
    pytest_output = str(steps['pytest']['output'])  # type: ignore[index]
    match = re.search(r'^(\d+) passed', pytest_output, re.MULTILINE)
    steps['pytest_passed'] = int(match.group(1)) if match else None

    for name in ('organizations', 'sites'):
        ddl = str(CreateTable(Base.metadata.tables[name]).compile(dialect=postgresql.dialect()))
        steps[f'ddl_{name}'] = {'output': ddl.strip()}

    results['steps'] = steps
    (OUT / 'ACCEPTANCE.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    for name, step in steps.items():
        if isinstance(step, dict) and 'exit' in step:
            print(f'{name}: exit={step["exit"]}')
    print(f'pytest passed: {steps["pytest_passed"]}')
    print(f'evidence -> {OUT / "ACCEPTANCE.json"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
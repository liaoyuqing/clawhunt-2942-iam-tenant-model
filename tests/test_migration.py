"""AC1: upgrade head -> downgrade -1 -> upgrade head, and zero autogenerate drift."""
from __future__ import annotations

import uuid

from tests.conftest import _database_url, _psycopg_connect, run_alembic

TABLES = {"organizations", "sites", "employees"}
INDEX_NAME = "uq_sites_org_code_active"


def _tables(schema: str) -> set[str]:
    with _psycopg_connect(_database_url()) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_type = 'BASE TABLE'",
            (schema,),
        ).fetchall()
    return {row[0] for row in rows}


def _indexes(schema: str) -> set[str]:
    with _psycopg_connect(_database_url()) as conn:
        rows = conn.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname = %s",
            (schema,),
        ).fetchall()
    return {row[0] for row in rows}


def test_upgrade_check_downgrade_roundtrip() -> None:
    schema = f"t2942_mig_{uuid.uuid4().hex[:10]}"
    with _psycopg_connect(_database_url()) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
    try:
        up = run_alembic("upgrade", "head", schema=schema)
        assert up.returncode == 0, up.stderr
        assert TABLES <= _tables(schema)
        assert INDEX_NAME in _indexes(schema)

        check = run_alembic("check", schema=schema)
        assert check.returncode == 0, check.stdout + check.stderr
        assert "No new upgrade operations detected" in check.stdout + check.stderr

        down = run_alembic("downgrade", "-1", schema=schema)
        assert down.returncode == 0, down.stderr
        assert TABLES.isdisjoint(_tables(schema))
        assert INDEX_NAME not in _indexes(schema)

        again = run_alembic("upgrade", "head", schema=schema)
        assert again.returncode == 0, again.stderr
        assert TABLES <= _tables(schema)
        assert INDEX_NAME in _indexes(schema)
    finally:
        with _psycopg_connect(_database_url()) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def test_partial_index_predicate_is_deleted_at_is_null(migrated: str) -> None:
    with _psycopg_connect(_database_url()) as conn:
        row = conn.execute(
            "SELECT indexdef FROM pg_indexes WHERE schemaname = %s AND indexname = %s",
            (migrated, INDEX_NAME),
        ).fetchone()
    assert row is not None
    definition = row[0]
    assert "UNIQUE INDEX" in definition
    assert "(org_id, code)" in definition
    assert "WHERE (deleted_at IS NULL)" in definition
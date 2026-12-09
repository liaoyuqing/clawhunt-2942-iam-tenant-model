"""Test harness: every session runs in its own throw-away PostgreSQL schema."""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set; integration tests need PostgreSQL 16", allow_module_level=True)
    return url


def _psycopg_connect(url: str):
    return psycopg.connect(url.replace("+psycopg", ""), autocommit=True)


def run_alembic(*args: str, schema: str) -> subprocess.CompletedProcess[str]:
    """Invoke the alembic CLI in a subprocess (exactly what operators run)."""
    env = os.environ.copy()
    env["DATABASE_URL"] = _database_url()
    env["APP_DB_SCHEMA"] = schema
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(scope="session")
def schema_name() -> str:
    name = f"t2942_{uuid.uuid4().hex[:10]}"
    with _psycopg_connect(_database_url()) as conn:
        conn.execute(f'CREATE SCHEMA "{name}"')
    try:
        yield name
    finally:
        with _psycopg_connect(_database_url()) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')


@pytest.fixture(scope="session")
def migrated(schema_name: str) -> str:
    result = run_alembic("upgrade", "head", schema=schema_name)
    assert result.returncode == 0, result.stderr
    return schema_name


@pytest.fixture(scope="session")
def engine(migrated: str):
    eng = create_engine(
        _database_url(),
        connect_args={"options": f"-csearch_path={migrated}"},
    )
    yield eng
    eng.dispose()


@pytest.fixture()
def session(engine) -> Session:
    """Fresh session per test; every test starts by wiping the tenant tables."""
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        db.execute(text("TRUNCATE employees, sites, organizations RESTART IDENTITY CASCADE"))
        db.commit()
        yield db
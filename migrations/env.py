"""Alembic environment: URL from environment, metadata from app.models.

Two deployment shapes are supported:

* default - tables live in the connection's default schema; plain Alembic.
* APP_DB_SCHEMA set - the tables live in one named schema of a shared
  database instance (CI and per-ticket test schemas). The connect-time
  search_path is that schema alone, so every DDL and reflection statement
  resolves there and never sees the other schemas of the instance; autogenerate
  and "alembic check" therefore compare against the ticket's own tables only.
"""
from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models import Base  # noqa: E402  (imports every model)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

URL = os.environ.get("DATABASE_URL", "").strip()
if URL:
    config.set_main_option("sqlalchemy.url", URL.replace("%", "%%"))

target_metadata = Base.metadata


def _schema() -> str | None:
    value = os.environ.get("APP_DB_SCHEMA", "").strip()
    return value or None


def _configure_kwargs() -> dict[str, object]:
    return {
        "target_metadata": target_metadata,
        "compare_type": True,
        "compare_server_default": True,
    }


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **_configure_kwargs(),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # psycopg3 only applies options= at connect time, so the search_path is
    # pinned there: it must hold before Alembic reads the version table.
    connect_args: dict[str, object] = {}
    schema = _schema()
    if schema:
        connect_args["options"] = f"-csearch_path={schema}"
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, **_configure_kwargs())
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
"""Engine and session wiring. The database URL is read from the environment only."""
from __future__ import annotations

import os
import re
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL_ENV = "DATABASE_URL"
SCHEMA_ENV = "APP_DB_SCHEMA"


def get_database_url() -> str:
    url = os.environ.get(DATABASE_URL_ENV, "").strip()
    if not url:
        raise RuntimeError(
            f"{DATABASE_URL_ENV} is not set; export it (see .env.example) before running."
        )
    return url


def get_schema() -> str | None:
    value = os.environ.get(SCHEMA_ENV, "").strip()
    return value or None


def make_engine(url: str | None = None, schema: str | None = None) -> Engine:
    """Build an engine; search_path honours the schema override when one is given."""
    target = url or get_database_url()
    chosen = schema if schema is not None else (None if url else get_schema())
    connect_args: dict[str, object] = {}
    if chosen:
        connect_args["options"] = f"-csearch_path={chosen},public"
    return create_engine(target, pool_pre_ping=True, connect_args=connect_args)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def masked_url(url: str | None = None) -> str:
    """Render a URL with the password removed, safe for logs and docs."""
    rendered = make_url(url or get_database_url()).render_as_string(hide_password=True)
    return rendered


_HOST_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_PORT_RE = re.compile(r":\d{2,5}(?=/)")
_NAME_RE = re.compile(r"/(?P<db>[^/?]+)(?=$|\?)")


def loggable_url(url: str | None = None) -> str:
    """Masked URL with host, port and database name redacted, safe to paste."""
    rendered = masked_url(url)
    rendered = _HOST_RE.sub("<db-host>", rendered)
    rendered = _PORT_RE.sub(":<db-port>", rendered)
    return _NAME_RE.sub("/<db-name>", rendered)


_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _factory
    if _factory is None:
        _factory = make_session_factory(get_engine())
    return _factory


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()

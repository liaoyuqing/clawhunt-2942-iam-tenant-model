"""Multi-tenant base tables: organizations (groups) and sites (member clubs)."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, SoftDeleteMixin, TimestampMixin, uuid_pk_column

ORG_CODE_PATTERN = "^[a-z0-9-]{3,32}$"
SITE_CODE_PATTERN = "^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$"


class OrganizationStatus(enum.StrEnum):
    active = "active"
    suspended = "suspended"


class SiteStatus(enum.StrEnum):
    preparing = "preparing"
    active = "active"
    closed = "closed"


class Organization(TimestampMixin, SoftDeleteMixin, Base):
    """A member group (tenant root)."""

    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = uuid_pk_column()
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[OrganizationStatus] = mapped_column(
        Enum(
            OrganizationStatus,
            name="organization_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=16,
        ),
        nullable=False,
        server_default=text("'active'"),
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    sites: Mapped[list[Site]] = relationship(back_populates="organization")

    __table_args__ = (
        UniqueConstraint("code", name="uq_organizations_code"),
        CheckConstraint(f"code ~ '{ORG_CODE_PATTERN}'", name="ck_organizations_code_format"),
    )


class Site(TimestampMixin, SoftDeleteMixin, Base):
    """A member club owned by one group."""

    __tablename__ = "sites"

    id: Mapped[uuid.UUID] = uuid_pk_column()
    org_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_sites_org_id"),
        nullable=False,
        index=True,
    )
    # Platform-wide column contract reserves site_id on every business table.
    # A club row is itself a site, so the column repeats the row's own key.
    site_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    city: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=text("'Asia/Shanghai'")
    )
    status: Mapped[SiteStatus] = mapped_column(
        Enum(
            SiteStatus,
            name="site_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=16,
        ),
        nullable=False,
        server_default=text("'preparing'"),
    )
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="sites")

    __table_args__ = (
        # Only live rows compete for (org_id, code): a soft-deleted code is free again.
        Index(
            "uq_sites_org_code_active",
            "org_id",
            "code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(f"code ~ '{SITE_CODE_PATTERN}'", name="ck_sites_code_format"),
        CheckConstraint("length(btrim(timezone)) > 0", name="ck_sites_timezone_not_blank"),
    )
"""tenant base: organizations, sites, employees stub

Revision ID: ee1e5b6aa42c
Revises:
Create Date: 2026-12-09 12:42:02.999837

Creates the multi-tenant base tables, the partial unique index that only
competes over live rows, and the audit/soft-delete columns. downgrade() is
the exact mirror and drops every object in reverse dependency order.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "ee1e5b6aa42c"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORG_STATUS = sa.Enum(
    "active", "suspended",
    name="organization_status",
    native_enum=False,
    create_constraint=True,
    length=16,
)
SITE_STATUS = sa.Enum(
    "preparing", "active", "closed",
    name="site_status",
    native_enum=False,
    create_constraint=True,
    length=16,
)
EMPLOYEE_STATUS = sa.Enum(
    "active", "inactive",
    name="employee_status",
    native_enum=False,
    create_constraint=True,
    length=16,
)


def _audit_columns() -> list[sa.schema.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "status",
            ORG_STATUS,
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        *_audit_columns(),
        sa.CheckConstraint(
            "code ~ '^[a-z0-9-]{3,32}$'",
            name="ck_organizations_code_format",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organizations"),
        sa.UniqueConstraint("code", name="uq_organizations_code"),
    )

    op.create_table(
        "sites",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("site_id", sa.UUID(), nullable=True),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("city", sa.String(length=64), nullable=True),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default=sa.text("'Asia/Shanghai'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            SITE_STATUS,
            server_default=sa.text("'preparing'"),
            nullable=False,
        ),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        *_audit_columns(),
        sa.CheckConstraint(
            "code ~ '^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$'",
            name="ck_sites_code_format",
        ),
        sa.CheckConstraint(
            "length(btrim(timezone)) > 0",
            name="ck_sites_timezone_not_blank",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name="fk_sites_org_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sites"),
    )
    op.create_index("ix_sites_org_id", "sites", ["org_id"], unique=False)
    # Uniqueness over live rows only, so a soft-deleted code can be reused.
    op.create_index(
        "uq_sites_org_code_active",
        "sites",
        ["org_id", "code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "employees",
        sa.Column(
            "id",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("org_id", sa.UUID(), nullable=False),
        sa.Column("site_id", sa.UUID(), nullable=True),
        sa.Column(
            "site_ids",
            postgresql.ARRAY(sa.UUID()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("display_name", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            EMPLOYEE_STATUS,
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        *_audit_columns(),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name="fk_employees_org_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["sites.id"],
            name="fk_employees_site_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_employees"),
    )
    op.create_index("ix_employees_org_id", "employees", ["org_id"], unique=False)
    op.create_index("ix_employees_site_id", "employees", ["site_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_employees_site_id", table_name="employees")
    op.drop_index("ix_employees_org_id", table_name="employees")
    op.drop_table("employees")
    op.drop_index("uq_sites_org_code_active", table_name="sites")
    op.drop_index("ix_sites_org_id", table_name="sites")
    op.drop_table("sites")
    op.drop_table("organizations")

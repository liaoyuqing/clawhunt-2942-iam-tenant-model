"""Employee stub: the IAM employee ticket owns the real table.

The tenant ticket only reads the columns it needs to refuse a soft delete while
a club still has active staff, plus the current-employee stub, so the table
keeps the platform-wide columns and those fields only. Marked as an
integration point in README.
"""
from __future__ import annotations

import enum
import uuid

from sqlalchemy import Enum, ForeignKey, String, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SoftDeleteMixin, TimestampMixin, uuid_pk_column


class EmployeeStatus(enum.StrEnum):
    active = "active"
    inactive = "inactive"


class Employee(TimestampMixin, SoftDeleteMixin, Base):
    """INTERFACE STUB: swap in the real IAM employee model when it lands."""

    __tablename__ = "employees"

    id: Mapped[uuid.UUID] = uuid_pk_column()
    org_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_employees_org_id"),
        nullable=False,
        index=True,
    )
    # Home club; drives the soft-delete guard.
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("sites.id", ondelete="RESTRICT", name="fk_employees_site_id"),
        nullable=True,
        index=True,
    )
    # Additional clubs the employee may access; drives GET /api/iam/sites.
    site_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)),
        nullable=False,
        server_default=text("'{}'::uuid[]"),
    )
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[EmployeeStatus] = mapped_column(
        Enum(
            EmployeeStatus,
            name="employee_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=16,
        ),
        nullable=False,
        server_default=text("'active'"),
    )

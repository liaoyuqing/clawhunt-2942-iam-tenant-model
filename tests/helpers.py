"""Shared builders for tenant tests."""
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.employee import Employee, EmployeeStatus
from app.models.tenant import Organization, OrganizationStatus
from app.schemas.tenant import SiteCreate


def make_org(
    session: Session,
    code: str = "demo-group",
    status: OrganizationStatus = OrganizationStatus.active,
) -> Organization:
    org = Organization(code=code, name="Demo Group", status=status.value)
    session.add(org)
    session.commit()
    # Re-read so callers always get a live instance, never an expired one.
    return session.get(Organization, org.id)


def make_employee(
    session: Session,
    org_id: uuid.UUID,
    site_id: uuid.UUID | None = None,
    status: EmployeeStatus = EmployeeStatus.active,
) -> Employee:
    employee = Employee(
        org_id=org_id,
        site_id=site_id,
        site_ids=[site_id] if site_id else [],
        display_name="Demo Staff",
        status=status.value,
    )
    session.add(employee)
    session.commit()
    session.refresh(employee)
    return employee


def site_payload(code: str = "sh-01", **extra: object) -> SiteCreate:
    data: dict[str, object] = {"code": code, "name": f"Club {code}", "city": "Shanghai"}
    data.update(extra)
    return SiteCreate(**data)


def table_names(session: Session) -> set[str]:
    rows = session.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'"
        )
    )
    return {row[0] for row in rows}
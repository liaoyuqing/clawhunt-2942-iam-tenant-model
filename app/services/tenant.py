"""Tenant service: every write goes through these guards."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import (
    DuplicateSiteCode,
    OrgNotFound,
    OrgSuspended,
    SiteHasActiveEmployees,
    SiteNotFound,
)
from app.models.employee import Employee, EmployeeStatus
from app.models.tenant import Organization, OrganizationStatus, Site, SiteStatus
from app.schemas.tenant import SiteCreate

PARTIAL_UNIQUE_INDEX = "uq_sites_org_code_active"


def list_sites(
    session: Session,
    org_id: uuid.UUID,
    *,
    allowed_site_ids: list[uuid.UUID] | None = None,
) -> list[Site]:
    """Live clubs of one group, optionally narrowed to the caller's grants."""
    stmt = (
        select(Site)
        .where(Site.org_id == org_id, Site.deleted_at.is_(None))
        .order_by(Site.code)
    )
    if allowed_site_ids is not None:
        if not allowed_site_ids:
            return []
        stmt = stmt.where(Site.id.in_(allowed_site_ids))
    return list(session.scalars(stmt))


def get_organization(session: Session, org_id: uuid.UUID) -> Organization:
    org = session.get(Organization, org_id)
    if org is None or org.deleted_at is not None:
        raise OrgNotFound(f"organization {org_id} does not exist")
    return org


def count_active_employees(session: Session, site_id: uuid.UUID) -> int:
    """Integration point: the IAM employee table (stub) answers this question."""
    stmt = select(func.count()).select_from(Employee).where(
        Employee.site_id == site_id,
        Employee.status == EmployeeStatus.active,
        Employee.deleted_at.is_(None),
    )
    count = session.scalar(stmt)
    return int(count or 0)


def _status_of(org: Organization) -> OrganizationStatus:
    """Normalise the status column, which may arrive as str or enum."""
    return OrganizationStatus(str(org.status))


def create_site(
    session: Session,
    org_id: uuid.UUID,
    payload: SiteCreate,
    *,
    created_by: uuid.UUID | None = None,
    commit: bool = True,
) -> Site:
    """Create a club; raises OrgSuspended / DuplicateSiteCode (both 409)."""
    # Lock the group row so two concurrent creates both see the latest state.
    org = session.execute(
        select(Organization).where(Organization.id == org_id).with_for_update()
    ).scalar_one_or_none()
    if org is None or org.deleted_at is not None:
        raise OrgNotFound(f"organization {org_id} does not exist")
    # Compare by value: the ORM hands back the stored string when a row was
    # flushed earlier in the same session, and only a fresh load gives the enum.
    if _status_of(org) is OrganizationStatus.suspended:
        raise OrgSuspended(f"organization {org.code} is suspended; no new clubs allowed")

    site = Site(
        org_id=org.id,
        code=payload.code,
        name=payload.name,
        city=payload.city,
        timezone=payload.timezone,
        status=SiteStatus(payload.status.value),
        opened_at=payload.opened_at,
        created_by=created_by,
    )
    session.add(site)
    try:
        session.flush()
    except IntegrityError as exc:
        # The flush failed; end the failed transaction so callers can retry.
        session.rollback()
        if PARTIAL_UNIQUE_INDEX not in str(exc.orig):
            raise
        # Only the partial unique index means a live duplicate; other
        # integrity errors are not a 409 and keep their own status.
        raise DuplicateSiteCode(
            f"site code {payload.code!r} already exists in this group"
        ) from exc
    # site_id mirrors the row key (platform column contract).
    site.site_id = site.id
    if commit:
        session.commit()
        session.refresh(site)
    return site


def soft_delete_site(
    session: Session,
    site_id: uuid.UUID,
    *,
    actor_id: uuid.UUID | None = None,
    commit: bool = True,
) -> Site:
    """Soft delete; refuses (409) while the club still has active staff."""
    site = session.execute(
        select(Site).where(Site.id == site_id).with_for_update()
    ).scalar_one_or_none()
    if site is None:
        raise SiteNotFound(f"site {site_id} does not exist")
    if site.deleted_at is not None:
        return site
    staff = count_active_employees(session, site.id)
    if staff:
        raise SiteHasActiveEmployees(
            f"site {site.code} still has {staff} active employee(s)"
        )
    now = datetime.now(timezone.utc)
    site.deleted_at = now
    site.updated_at = now
    if commit:
        session.commit()
    return site
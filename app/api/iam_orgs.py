"""Read-only IAM endpoints for the current group and its clubs."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_employee
from app.schemas.tenant import EmployeeRead, OrganizationRead, SiteListRead, SiteRead
from app.services.tenant import get_organization, list_sites

router = APIRouter(prefix="/api/iam", tags=["iam"])

SessionDep = Annotated[Session, Depends(get_db)]
EmployeeDep = Annotated[EmployeeRead, Depends(get_current_employee)]


@router.get("/orgs/current", response_model=OrganizationRead)
def read_current_org(session: SessionDep, employee: EmployeeDep) -> OrganizationRead:
    """The group the caller belongs to; read paths ignore group status."""
    org = get_organization(session, employee.org_id)
    return OrganizationRead.model_validate(org)


@router.get("/sites", response_model=SiteListRead)
def read_sites(session: SessionDep, employee: EmployeeDep) -> SiteListRead:
    """Live clubs of the caller's group that the caller is granted."""
    allowed = employee.site_ids or None
    sites = list_sites(session, employee.org_id, allowed_site_ids=allowed)
    items = [SiteRead.model_validate(site) for site in sites]
    return SiteListRead(items=items, total=len(items))

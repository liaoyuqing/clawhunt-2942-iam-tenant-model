"""Write endpoint for clubs: POST /api/iam/sites (mounted by app.main)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_employee
from app.schemas.tenant import EmployeeRead, SiteCreate, SiteRead
from app.services.tenant import create_site

router = APIRouter(prefix="/api/iam", tags=["iam"])

SessionDep = Annotated[Session, Depends(get_db)]
EmployeeDep = Annotated[EmployeeRead, Depends(get_current_employee)]


@router.post("/sites", response_model=SiteRead, status_code=status.HTTP_201_CREATED)
def create_site_endpoint(
    payload: SiteCreate,
    session: SessionDep,
    employee: EmployeeDep,
) -> SiteRead:
    """409 ORG_SUSPENDED when the group is suspended; 409 on a duplicate code."""
    site = create_site(session, employee.org_id, payload, created_by=employee.id)
    return SiteRead.model_validate(site)

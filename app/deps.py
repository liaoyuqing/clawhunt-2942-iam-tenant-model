"""Request dependencies. The current employee is an explicit stub for now."""
from __future__ import annotations

import os
import uuid
from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import DomainError
from app.models.employee import Employee, EmployeeStatus
from app.schemas.tenant import EmployeeRead

STUB_ENV = "STUB_EMPLOYEE_ID"


@lru_cache(maxsize=1)
def _stub_identity() -> uuid.UUID | None:
    """STUB: read the caller id from the environment until SSO/JWT lands."""
    raw = os.environ.get(STUB_ENV, "").strip()
    if not raw:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise RuntimeError(f"{STUB_ENV} is not a UUID: {raw!r}") from exc


def get_current_employee(session: Session = Depends(get_db)) -> EmployeeRead:
    # STUB DEPENDENCY: replace with the IAM token exchange. The rest of the API
    # only relies on org_id plus the list of granted site ids returned here.
    employee_id = _stub_identity()
    if employee_id is None:
        raise DomainError(
            f"current employee stub is not configured ({STUB_ENV})",
            code="STUB_EMPLOYEE_UNAVAILABLE",
            status_code=503,
        )
    employee = session.get(Employee, employee_id)
    if (
        employee is None
        or employee.deleted_at is not None
        or employee.status is not EmployeeStatus.active
    ):
        raise DomainError(
            "current employee is not active", code="EMPLOYEE_INACTIVE", status_code=403
        )
    return EmployeeRead(
        id=employee.id,
        org_id=employee.org_id,
        display_name=employee.display_name,
        site_ids=employee.site_ids,
    )

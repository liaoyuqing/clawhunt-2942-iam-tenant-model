"""Domain errors carry the HTTP status and a stable machine-readable code."""
from __future__ import annotations


class DomainError(Exception):
    status_code: int = 400
    code: str = "DOMAIN_ERROR"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class OrgNotFound(DomainError):
    status_code = 404
    code = "ORG_NOT_FOUND"


class SiteNotFound(DomainError):
    status_code = 404
    code = "SITE_NOT_FOUND"


class OrgSuspended(DomainError):
    status_code = 409
    code = "ORG_SUSPENDED"


class SiteHasActiveEmployees(DomainError):
    status_code = 409
    code = "SITE_HAS_ACTIVE_EMPLOYEES"


class DuplicateSiteCode(DomainError):
    status_code = 409
    code = "SITE_CODE_DUPLICATE"

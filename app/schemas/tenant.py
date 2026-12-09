"""Pydantic v2 schemas for the tenant read API."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

ORG_CODE_RE = re.compile(r"^[a-z0-9-]{3,32}$")
SITE_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$")


class OrgStatusIn(StrEnum):
    active = "active"
    suspended = "suspended"


class SiteStatusOut(StrEnum):
    preparing = "preparing"
    active = "active"
    closed = "closed"


class _ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OrganizationRead(_ORMModel):
    id: uuid.UUID
    code: str
    name: str
    status: OrgStatusIn
    settings: dict[str, Any]
    created_at: datetime
    created_by: uuid.UUID | None = None
    updated_at: datetime
    deleted_at: datetime | None = None


class SiteRead(_ORMModel):
    id: uuid.UUID
    org_id: uuid.UUID
    code: str
    name: str
    city: str | None = None
    timezone: str
    status: SiteStatusOut
    opened_at: datetime | None = None
    created_at: datetime
    created_by: uuid.UUID | None = None
    updated_at: datetime
    deleted_at: datetime | None = None


class SiteCreate(BaseModel):
    """Write payload; the org-state guard lives in the service, not here."""

    code: str = Field(min_length=3, max_length=32)
    name: str = Field(min_length=1, max_length=128)
    city: str | None = Field(default=None, max_length=64)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    status: SiteStatusOut = SiteStatusOut.preparing
    opened_at: datetime | None = None

    @field_validator("code")
    @classmethod
    def _code_allowed(cls, value: str) -> str:
        if not SITE_CODE_RE.match(value):
            raise ValueError(
                "site code must be 3-32 chars of lowercase letters, digits or hyphens, "
                "starting and ending with a letter or digit"
            )
        return value


class EmployeeRead(_ORMModel):
    """Current-employee payload served by the stub dependency."""

    id: uuid.UUID
    org_id: uuid.UUID
    display_name: str
    site_ids: list[uuid.UUID] = Field(default_factory=list)


class SiteListRead(BaseModel):
    items: list[SiteRead]
    total: int
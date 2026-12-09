"""Import all models so that Base.metadata is complete for Alembic autogenerate."""
from app.models.base import Base, SoftDeleteMixin, TimestampMixin, uuid_pk_column
from app.models.employee import Employee
from app.models.tenant import Organization, OrganizationStatus, Site, SiteStatus

__all__ = [
    "Base",
    "Employee",
    "Organization",
    "OrganizationStatus",
    "Site",
    "SiteStatus",
    "SoftDeleteMixin",
    "TimestampMixin",
    "uuid_pk_column",
]

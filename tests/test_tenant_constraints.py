"""AC2 (partial unique index) and the soft-delete employee guard."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.errors import DuplicateSiteCode, SiteHasActiveEmployees
from app.models.employee import EmployeeStatus
from app.models.tenant import Site, SiteStatus
from app.services.tenant import count_active_employees, create_site, soft_delete_site
from tests.helpers import make_employee, make_org, site_payload


def test_duplicate_code_in_same_org_fails_then_soft_deleted_code_is_reusable(session) -> None:
    org = make_org(session)
    first = create_site(session, org.id, site_payload("sh-01"))
    assert first.code == "sh-01"

    with pytest.raises(DuplicateSiteCode) as excinfo:
        create_site(session, org.id, site_payload("sh-01"))
    assert excinfo.value.status_code == 409

    # The raw constraint is a partial unique index over live rows only.
    session.add(
        Site(org_id=org.id, code="sh-01", name="raw duplicate", timezone="Asia/Shanghai")
    )
    with pytest.raises(IntegrityError) as raw:
        session.flush()
    assert raw.value.orig.diag.constraint_name == "uq_sites_org_code_active"
    session.rollback()

    live_before = session.scalar(
        select(func.count()).select_from(Site).where(Site.org_id == org.id, Site.deleted_at.is_(None))
    )
    assert live_before == 1

    soft_delete_site(session, first.id)
    assert session.get(Site, first.id).deleted_at is not None

    # AC2 second half: the code is free again once the old row is soft-deleted.
    second = create_site(session, org.id, site_payload("sh-01"))
    assert second.id != first.id
    total = session.scalar(select(func.count()).select_from(Site).where(Site.code == "sh-01"))
    assert total == 2


def test_same_code_allowed_across_orgs(session) -> None:
    org_a = make_org(session, code="group-a")
    org_b = make_org(session, code="group-b")
    site_a = create_site(session, org_a.id, site_payload("sh-01"))
    site_b = create_site(session, org_b.id, site_payload("sh-01"))
    assert site_a.code == site_b.code == "sh-01"
    assert site_a.org_id != site_b.org_id


def test_soft_delete_blocked_while_site_has_active_employees(session) -> None:
    org = make_org(session)
    site = create_site(session, org.id, site_payload("sh-02"))
    staff = make_employee(session, org.id, site_id=site.id)
    assert count_active_employees(session, site.id) == 1

    with pytest.raises(SiteHasActiveEmployees) as excinfo:
        soft_delete_site(session, site.id)
    assert excinfo.value.status_code == 409
    assert session.get(Site, site.id).deleted_at is None

    staff.status = EmployeeStatus.inactive.value
    session.commit()
    assert count_active_employees(session, site.id) == 0

    soft_delete_site(session, site.id)
    assert session.get(Site, site.id).deleted_at is not None


def test_defaults_come_from_the_database(session) -> None:
    org = make_org(session)
    site = create_site(session, org.id, site_payload("sz-01"))
    assert site.timezone == "Asia/Shanghai"
    assert site.status.value == "preparing"
    assert site.created_at is not None
    assert site.created_at is not None


def test_blank_timezone_is_rejected_by_the_database(session) -> None:
    org = make_org(session)
    session.add(
        Site(
            org_id=org.id,
            code="sh-03",
            name="blank tz",
            timezone="  ",
            status=SiteStatus.preparing.value,
        )
    )
    with pytest.raises(IntegrityError) as raw:
        session.flush()
    assert raw.value.orig.diag.constraint_name == "ck_sites_timezone_not_blank"
    session.rollback()


def test_organization_code_format_is_enforced_by_the_database(session) -> None:
    with pytest.raises(IntegrityError) as raw:
        session.execute(
            text("INSERT INTO organizations (code, name) VALUES (:code, 'Bad Group')"),
            {"code": "Bad_Code"},
        )
    assert raw.value.orig.diag.constraint_name == "ck_organizations_code_format"
    session.rollback()
"""AC3 plus the two read-only endpoints, exercised through the ASGI app."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, update

from app import deps
from app.errors import OrgSuspended
from app.db import get_db
from app.main import create_app
from app.models.tenant import Organization, OrganizationStatus
from app.services.tenant import create_site, soft_delete_site
from tests.helpers import make_employee, make_org, site_payload


@pytest.fixture()
def client(session, monkeypatch):
    app = create_app()
    app.dependency_overrides[get_db] = lambda: session
    deps._stub_identity.cache_clear()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    deps._stub_identity.cache_clear()


def _login(monkeypatch, employee, site_ids=None) -> None:
    monkeypatch.setenv("STUB_EMPLOYEE_ID", str(employee.id))
    if site_ids is not None:
        employee.site_ids = site_ids


def test_suspended_org_returns_409_for_new_site(session, client, monkeypatch) -> None:
    org = make_org(session)
    staff = make_employee(session, org.id)
    _login(monkeypatch, staff)

    created = client.post("/api/iam/sites", json={"code": "sh-10", "name": "Club 10"})
    assert created.status_code == 201
    assert created.json()["timezone"] == "Asia/Shanghai"

    org = session.get(Organization, org.id)
    assert str(org.status) == OrganizationStatus.active.value
    org.status = OrganizationStatus.suspended.value
    session.commit()

    blocked = client.post("/api/iam/sites", json={"code": "sh-11", "name": "Club 11"})
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "ORG_SUSPENDED"

    # Reads are never blocked by the group status.
    listing = client.get("/api/iam/sites")
    assert listing.status_code == 200
    assert [row["code"] for row in listing.json()["items"]] == ["sh-10"]
    current = client.get("/api/iam/orgs/current")
    assert current.status_code == 200
    assert current.json()["status"] == "suspended"

    org.status = OrganizationStatus.active.value
    session.commit()
    allowed = client.post("/api/iam/sites", json={"code": "sh-11", "name": "Club 11"})
    assert allowed.status_code == 201


def test_service_layer_guard_applies_without_the_http_schema(session) -> None:
    org = make_org(session, status=OrganizationStatus.suspended)
    with pytest.raises(OrgSuspended) as excinfo:
        create_site(session, org.id, site_payload("sh-20"))
    assert excinfo.value.code == "ORG_SUSPENDED"
    assert excinfo.value.status_code == 409


def test_sites_endpoint_lists_granted_live_sites_only(session, client, monkeypatch) -> None:
    org = make_org(session)
    kept = create_site(session, org.id, site_payload("sh-01"))
    hidden = create_site(session, org.id, site_payload("sh-02"))
    removed = create_site(session, org.id, site_payload("sh-03"))
    soft_delete_site(session, removed.id)
    staff = make_employee(session, org.id, site_id=kept.id)
    _login(monkeypatch, staff, site_ids=[kept.id, removed.id])

    response = client.get("/api/iam/sites")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [row["id"] for row in body["items"]] == [str(kept.id)]
    assert str(hidden.id) not in {row["id"] for row in body["items"]}


def test_orgs_current_matches_the_stub_employee_group(session, client, monkeypatch) -> None:
    org = make_org(session, code="group-a")
    staff = make_employee(session, org.id)
    _login(monkeypatch, staff)
    response = client.get("/api/iam/orgs/current")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(org.id)
    assert body["code"] == "group-a"
    assert set(body) == {
        "id",
        "code",
        "name",
        "status",
        "settings",
        "created_at",
        "created_by",
        "updated_at",
        "deleted_at",
    }


def test_unconfigured_stub_returns_503(session, client, monkeypatch) -> None:
    monkeypatch.delenv("STUB_EMPLOYEE_ID", raising=False)
    response = client.get("/api/iam/sites")
    assert response.status_code == 503
    assert response.json()["code"] == "STUB_EMPLOYEE_UNAVAILABLE"


def test_unknown_org_is_404_not_409(session, client, monkeypatch) -> None:
    org = make_org(session)
    staff = make_employee(session, org.id)
    _login(monkeypatch, staff)
    session.execute(update(Organization).values(deleted_at=func.now()))
    session.commit()
    response = client.post("/api/iam/sites", json={"code": "sh-30", "name": "Club 30"})
    assert response.status_code == 404
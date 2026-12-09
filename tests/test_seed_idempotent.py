"""AC4: running the seed twice leaves the same row counts and the same ids."""
from __future__ import annotations

from sqlalchemy import select

from app.models.tenant import Organization, Site
from scripts.seed_tenant import counts, seed, stable_id


def _ids(session) -> dict[str, str]:
    orgs = session.scalars(select(Organization).order_by(Organization.code)).all()
    sites = session.scalars(select(Site).order_by(Site.code)).all()
    result = {f"org:{row.code}": str(row.id) for row in orgs}
    result.update({f"site:{row.code}": str(row.id) for row in sites})
    return result


def test_seed_twice_keeps_counts_and_ids(session) -> None:
    first = seed(session)
    session.commit()
    assert set(first.values()) >= {"inserted"}
    after_first = counts(session)
    ids_first = _ids(session)
    assert after_first == {"organizations": 1, "sites": 3}
    assert ids_first["org:demo-space-group"] == str(stable_id("org", "demo-space-group"))

    second = seed(session)
    session.commit()
    after_second = counts(session)
    ids_second = _ids(session)

    assert after_second == after_first == {"organizations": 1, "sites": 3}
    assert ids_second == ids_first


def test_seed_writes_the_agreed_demo_rows(session) -> None:
    seed(session)
    session.commit()
    org = session.scalars(
        select(Organization).where(Organization.code == "demo-space-group")
    ).one()
    sites = session.scalars(
        select(Site).where(Site.org_id == org.id).order_by(Site.code)
    ).all()
    assert org.name == "示例空间集团"
    assert org.settings == {
        "locale": "zh-CN",
        "seed": "demo",
        "timezone_default": "Asia/Shanghai",
    }
    assert [(s.code, s.name) for s in sites] == [
        ("demo-01", "示例一号会所"),
        ("demo-02", "示例二号会所"),
        ("demo-03", "示例三号会所"),
    ]
    assert {s.timezone for s in sites} == {"Asia/Shanghai"}
    assert all(s.site_id == s.id for s in sites)


def test_dry_run_changes_nothing(session) -> None:
    report = seed(session, dry_run=True)
    assert report["transaction"] == "rolled back (dry run)"
    assert counts(session) == {"organizations": 0, "sites": 0}
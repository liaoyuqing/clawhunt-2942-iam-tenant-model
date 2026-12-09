"""Idempotent seed of the demo group and its three demo clubs."""
from __future__ import annotations

import argparse
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_database_url, get_engine, loggable_url  # noqa: E402
from app.models.tenant import (  # noqa: E402
    Organization,
    OrganizationStatus,
    Site,
    SiteStatus,
)

# Fixed namespace + business keys give every row a deterministic UUID, so a
# re-run rewrites the same rows instead of inserting new ones.
SEED_NAMESPACE = uuid.UUID("6f1c4d2e-1a3b-4c5d-8e9f-0a1b2c3d4e5f")
DEFAULT_ORG_CODE = "demo-space-group"


@dataclass(frozen=True)
class SiteSpec:
    code: str
    name: str
    city: str
    status: str
    opened_at: datetime | None


def stable_id(kind: str, key: str) -> uuid.UUID:
    """Deterministic UUID v5 so re-running the seed never churns primary keys."""
    return uuid.uuid5(SEED_NAMESPACE, f"{kind}:{key}")


def site_specs(org_code: str) -> list[SiteSpec]:
    return [
        SiteSpec(
            code="demo-01",
            name="示例一号会所",
            city="上海",
            status=SiteStatus.active.value,
            opened_at=datetime(2024, 3, 1, tzinfo=timezone.utc),
        ),
        SiteSpec(
            code="demo-02",
            name="示例二号会所",
            city="杭州",
            status=SiteStatus.active.value,
            opened_at=datetime(2025, 1, 15, tzinfo=timezone.utc),
        ),
        SiteSpec(
            code="demo-03",
            name="示例三号会所",
            city="深圳",
            status=SiteStatus.preparing.value,
            opened_at=None,
        ),
    ]


def seed(session: Session, *, org_code: str = DEFAULT_ORG_CODE, dry_run: bool = False) -> dict[str, str]:
    """Upsert the demo group and clubs inside one transaction; return a report."""
    org_id = stable_id("org", org_code)
    report: dict[str, str] = {}
    org = session.get(Organization, org_id)
    if org is None:
        session.add(
            Organization(
                id=org_id,
                code=org_code,
                name="示例空间集团",
                status=OrganizationStatus.active.value,
                settings={"locale": "zh-CN", "seed": "demo", "timezone_default": "Asia/Shanghai"},
            )
        )
        report["organization"] = "inserted"
    else:
        report["organization"] = "kept"

    for spec in site_specs(org_code):
        site_id = stable_id("site", f"{org_code}/{spec.code}")
        site = session.get(Site, site_id)
        if site is None:
            session.add(
                Site(
                    id=site_id,
                    org_id=org_id,
                    code=spec.code,
                    name=spec.name,
                    city=spec.city,
                    timezone="Asia/Shanghai",
                    status=spec.status,
                    opened_at=spec.opened_at,
                )
            )
            report[f"site:{spec.code}"] = "inserted"
        else:
            report[f"site:{spec.code}"] = "kept"

    # Callers own the transaction: the CLI commits, --dry-run rolls back, and
    # tests keep their own session/transaction.
    session.flush()
    # site_id mirrors the row key on the clubs table (platform column contract).
    session.execute(text("UPDATE sites SET site_id = id WHERE site_id IS NULL"))
    if dry_run:
        report["transaction"] = "rolled back (dry run)"
        session.rollback()
    else:
        report["transaction"] = "pending commit"
    return report


def counts(session: Session) -> dict[str, int]:
    orgs = session.execute(text("SELECT count(*) FROM organizations")).scalar_one()
    sites = session.execute(text("SELECT count(*) FROM sites")).scalar_one()
    return {"organizations": int(orgs), "sites": int(sites)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print the plan, roll back")
    parser.add_argument(
        "--org-code",
        default=os.environ.get("SEED_ORG_CODE", DEFAULT_ORG_CODE),
        help="business key of the demo group",
    )
    args = parser.parse_args(argv)

    engine = get_engine()
    print(f"database: {loggable_url(get_database_url())}")
    from app.db import make_session_factory

    factory = make_session_factory(engine)
    with factory() as session:
        before = counts(session)
        report = seed(session, org_code=args.org_code, dry_run=args.dry_run)
        if not args.dry_run:
            session.commit()
        after = counts(session)
    for key in sorted(report):
        print(f"  {key}: {report[key]}")
    print(f"counts before: organizations={before['organizations']} sites={before['sites']}")
    print(f"counts after : organizations={after['organizations']} sites={after['sites']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
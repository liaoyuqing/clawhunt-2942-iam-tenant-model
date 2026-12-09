# 验收证据（真实 PostgreSQL 16）

本文件由 `scripts/record_checks.py` 生成 `docs/checks/ACCEPTANCE.json` 后整理；
所有命令均在真实 PostgreSQL 16.16 实例上执行，数据库 URL 由 `DATABASE_URL` 环境变量注入，
表建在独立 schema `tenant_checks` 中，跑完不污染其它 schema。

## AC1 迁移可升可降、无漂移

```
$ python -m alembic upgrade head          # exit 0
$ python -m alembic current
ee1e5b6aa42c (head)
$ python -m alembic check                 # exit 0
No new upgrade operations detected.
$ python -m alembic downgrade -1          # exit 0
$ python -m alembic current               # 空输出：已回到 base
$ python -m alembic upgrade head          # exit 0，再次升级成功
```

`alembic check` 在独立 schema 上跑，connect-time `search_path` 只指向该 schema，
因此共享实例上其它业务的表不会被误判为“待删除”。

## AC2 同集团重复 code 失败、软删后可复用

绕过应用层，直接对数据库发 SQL：

```
INSERT INTO organizations (id, code, name) VALUES ('<uuid>', 'ac2-group', 'AC2')  -- ok
INSERT INTO sites (org_id, code, name) VALUES ('<uuid>', 'ac2-01', 'first')      -- ok
INSERT INTO sites (org_id, code, name) VALUES ('<uuid>', 'ac2-01', 'second')     -- 失败
UniqueViolation: duplicate key value violates unique constraint "uq_sites_org_code_active"
DETAIL:  Key (org_id, code)=(<uuid>, ac2-01) already exists.
UPDATE sites SET deleted_at = now() WHERE org_id = '<uuid>' AND code = 'ac2-01'  -- ok, 1 行
INSERT INTO sites (org_id, code, name) VALUES ('<uuid>', 'ac2-01', 'third')      -- ok
SELECT count(*) FROM sites WHERE code = 'ac2-01' AND deleted_at IS NULL         -- 1
```

应用层同样的路径在 `tests/test_tenant_constraints.py` 里有断言（409 SITE_CODE_DUPLICATE、
跨集团同名允许、原始约束名 `uq_sites_org_code_active`）。

## AC3 集团 suspended 时新建会所 409

`tests/test_api_iam.py::test_suspended_org_returns_409_for_new_site`：集团处于 active 时新建 201；
把集团改成 suspended 后同一接口返回 `409 {"code": "ORG_SUSPENDED"}`，只读接口不受影响；
改回 active 后再次新建 201。

## AC4 种子连跑两次条数不变

```
$ python scripts/seed_tenant.py
  organization: inserted
  site:demo-01: inserted
  site:demo-02: inserted
  site:demo-03: inserted
counts before: organizations=0 sites=0
counts after : organizations=1 sites=3

$ python scripts/seed_tenant.py
  organization: kept
  site:demo-01: kept
  site:demo-02: kept
  site:demo-03: kept
counts before: organizations=1 sites=3
counts after : organizations=1 sites=3

$ python scripts/seed_tenant.py --dry-run
  organization: kept
  site:demo-01: kept
  site:demo-02: kept
  site:demo-03: kept
  transaction: rolled back (dry run)
counts before: organizations=1 sites=3
counts after : organizations=1 sites=3
```

## 测试套件

```
$ python -m pytest -p no:warnings
.................                                                        [100%]
17 passed
```

每个测试会话在库里建 `t2942_<随机>` schema，用子进程跑 `alembic upgrade head`，
用例之间 TRUNCATE 三张表，会话结束 DROP SCHEMA CASCADE；跑完后库中只剩本证据使用的 `tenant_checks`。

## 生成的 DDL

```sql
CREATE TABLE organizations (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	code VARCHAR(32) NOT NULL, name VARCHAR(128) NOT NULL,
	status VARCHAR(16) DEFAULT 'active' NOT NULL,
	settings JSONB DEFAULT '{}'::jsonb NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	deleted_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_organizations PRIMARY KEY (id),
	CONSTRAINT uq_organizations_code UNIQUE (code),
	CONSTRAINT ck_organizations_code_format CHECK (code ~ '^[a-z0-9-]{3,32}$'),
	CONSTRAINT organization_status CHECK (status IN ('active', 'suspended'))
);

CREATE TABLE sites (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	org_id UUID NOT NULL, site_id UUID,
	code VARCHAR(32) NOT NULL, name VARCHAR(128) NOT NULL, city VARCHAR(64),
	timezone VARCHAR(64) DEFAULT 'Asia/Shanghai' NOT NULL,
	status VARCHAR(16) DEFAULT 'preparing' NOT NULL,
	opened_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	deleted_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_sites PRIMARY KEY (id),
	CONSTRAINT ck_sites_code_format CHECK (code ~ '^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$'),
	CONSTRAINT ck_sites_timezone_not_blank CHECK (length(btrim(timezone)) > 0),
	CONSTRAINT fk_sites_org_id FOREIGN KEY(org_id) REFERENCES organizations (id) ON DELETE RESTRICT,
	CONSTRAINT site_status CHECK (status IN ('preparing', 'active', 'closed'))
);

CREATE UNIQUE INDEX uq_sites_org_code_active ON sites (org_id, code) WHERE deleted_at IS NULL;
CREATE INDEX ix_sites_org_id ON sites (org_id);
```

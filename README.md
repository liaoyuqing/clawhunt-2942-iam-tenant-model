# 会员空间平台 · 多租户基础表（organizations / sites）

SQLAlchemy 2 + Alembic 的多租户基础层：集团（organizations）与会所（sites）两张表、
两个只读 IAM 接口、一个幂等种子脚本，以及 PostgreSQL 16 上真跑通过的测试。

## 目录

```
app/models/base.py      声明式基类、命名约定、审计列、软删列
app/models/tenant.py    organizations / sites 模型与约束
app/models/employee.py  员工桩表（只含本单需要的列，标记为集成点）
app/schemas/tenant.py   Pydantic v2 读写模型
app/services/tenant.py  业务守卫：集团状态、重复编码、软删员工检查
app/api/iam_orgs.py     GET /api/iam/orgs/current、GET /api/iam/sites
app/api/sites_write.py  POST /api/iam/sites
app/deps.py             当前员工桩（环境变量 STUB_EMPLOYEE_ID）
migrations/versions/    建表迁移（含部分唯一索引）
scripts/seed_tenant.py  幂等种子，支持 --dry-run
tests/                  迁移、约束、种子、接口
```

## 字段表

### organizations（集团）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | uuid | PK，默认 gen_random_uuid() | 集团主键 |
| code | varchar(32) | NOT NULL，全局唯一 `uq_organizations_code` | 集团编码，`^[a-z0-9-]{3,32}$`（`ck_organizations_code_format`） |
| name | varchar(128) | NOT NULL | 集团名称 |
| status | varchar(16) | NOT NULL，默认 `active` | `active` / `suspended`（CHECK 约束） |
| settings | jsonb | NOT NULL，默认 `{}` | 集团级设置 |
| created_at | timestamptz | NOT NULL，默认 now() | 创建时间 |
| created_by | uuid | 可空 | 创建人（IAM 员工 id） |
| updated_at | timestamptz | NOT NULL，默认 now()，ORM onupdate | 更新时间 |
| deleted_at | timestamptz | 可空 | 非空即软删 |

### sites（会所）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | uuid | PK，默认 gen_random_uuid() | 会所主键 |
| org_id | uuid | NOT NULL，FK organizations.id，ON DELETE RESTRICT | 所属集团 |
| site_id | uuid | 可空 | 平台通用列，写入时等于本行 id |
| code | varchar(32) | NOT NULL | 会所编码，同集团内唯一，格式同集团编码 |
| name | varchar(128) | NOT NULL | 会所名称 |
| city | varchar(64) | 可空 | 所在城市 |
| timezone | varchar(64) | NOT NULL，**server_default** `Asia/Shanghai` | 时区 |
| status | varchar(16) | NOT NULL，server_default `preparing` | `preparing` / `active` / `closed` |
| opened_at | timestamptz | 可空 | 开业时间 |
| created_at / created_by / updated_at / deleted_at | 同上 | 同上 | 审计与软删 |

### 关键约束

* `uq_sites_org_code_active`：`CREATE UNIQUE INDEX ... ON sites (org_id, code) WHERE deleted_at IS NULL`。
  只有**未软删**的行参与唯一性，所以软删除后同一编码可以重新启用；跨集团同名编码互不冲突。
* `ck_organizations_code_format` / `ck_sites_code_format`：编码格式在库里也校验一次，不依赖应用层。
* `ck_sites_site_status`：状态枚举；`ck_sites_timezone_not_blank`：时区不能是空白串。
* `employees` 是桩表：员工主数据由 IAM 工单负责，本单只用它回答“会所是否还有在职员工”，
  以及为当前员工桩提供身份。

## 业务规则

1. 集团 `suspended` 时新建会所返回 `409 ORG_SUSPENDED`；服务层对集团行 `SELECT ... FOR UPDATE`，
   避免与并发挂起操作竞态。只读接口不受集团状态影响。
2. 同集团内插入重复编码返回 `409 SITE_CODE_DUPLICATE`（由部分唯一索引兜底，错误信息里校验索引名，
   不是靠先查后插）。
3. 软删除会所前统计在职员工（`employees.status = active AND deleted_at IS NULL`），
   大于 0 返回 `409 SITE_HAS_ACTIVE_EMPLOYEES`。
4. 员工不存在或已停用：`403 EMPLOYEE_INACTIVE`；未配置当前员工桩：`503 STUB_EMPLOYEE_UNAVAILABLE`。

## 运行

数据库连接只从环境变量读取，仓库里不放任何凭据：

```bash
export DATABASE_URL='postgresql+psycopg://<user>:<password>@<db-host>:<db-port>/<db-name>'
# 共享实例上可用独立 schema 隔离本单的表
export APP_DB_SCHEMA=tenant_dev
python -m alembic upgrade head
python -m alembic check        # 应用模型与库结构零漂移
python -m alembic downgrade -1 # 回滚，与 upgrade 完全对称
python scripts/seed_tenant.py            # 幂等种子
python scripts/seed_tenant.py --dry-run  # 只看计划，整体回滚
python -m pytest
```

`APP_DB_SCHEMA` 只影响连接时的 `search_path`，`alembic check` 因此只比对本单自己的表；
共享实例上其它 schema 的表不会被当成漂移。

## 种子数据

| 对象 | code | 名称 | 说明 |
| --- | --- | --- | --- |
| 集团 | demo-space-group | 示例空间集团 | settings 带 locale=zh-CN |
| 会所 | demo-01 | 示例一号会所 | active，2024-03-01 开业 |
| 会所 | demo-02 | 示例二号会所 | active，2025-01-15 开业 |
| 会所 | demo-03 | 示例三号会所 | preparing，未开业 |

所有主键由 `uuid.uuid5(SEED_NAMESPACE, "kind:business-key")` 生成，重复执行只做 upsert，
行数、主键都不变（`tests/test_seed_idempotent.py` 断言）。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /api/iam/orgs/current | 当前员工所属集团（含 settings） |
| GET | /api/iam/sites | 当前员工可见的未软删会所，按 code 排序 |
| POST | /api/iam/sites | 新建会所，201；集团挂起/编码重复 409 |
| GET | /healthz | 存活探针 |

错误体统一为 `{"code": "ORG_SUSPENDED", "message": "..."}`。
当前员工是桩：设置 `STUB_EMPLOYEE_ID` 为员工 uuid，接口从 `employees` 读取其 org_id 与可访问会所。

## 测试

`tests/conftest.py` 每个会话建一个 `t2942_<随机>` schema，`alembic upgrade head` 用子进程跑
（和运维实际执行的命令一致），用例之间 TRUNCATE，结束 DROP SCHEMA CASCADE，库上不留残留表。
需要可达的 PostgreSQL 16，未设置 `DATABASE_URL` 时整组测试 skip。

## 对接点

| 对接点 | 现状 | 替换时机 |
| --- | --- | --- |
| `app/deps.py::get_current_employee` | 从环境变量 `STUB_EMPLOYEE_ID` 读员工 id，再去 `employees` 查身份 | IAM 统一认证工单落地后改成令牌解析，返回同样的 `EmployeeRead`（id、org_id、site_ids） |
| `app/models/employee.py` | 只含本单需要的列（org_id、归属会所、可访问会所、在职状态） | 员工主数据工单上线后合并为正式表，`count_active_employees` 的查询条件保持 `status = active AND deleted_at IS NULL` |
| `app/services/tenant.py::count_active_employees` | 直接数 `employees` | 员工表换主后只需确认列名一致 |
| `scripts/seed_tenant.py` | 虚构集团与会所，固定 UUID v5 | 生产环境不执行；只用于本地与预发演示 |

以上接缝都在 README 与本文件登记；接口契约（HTTP 路径、错误码、响应字段）不随桩替换而变化。
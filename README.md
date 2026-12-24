# Gym CMS backend

Django REST Framework API for a gym management system (tenants, members, plans, memberships, billing, attendance, expenses, reports).

## Setup

```bash
python -m venv venv
venv/bin/pip install -r requirements-dev.txt
cp .env.example .env   # fill in database and Django values
venv/bin/python manage.py migrate
```

## Run

```bash
venv/bin/python manage.py runserver
```

API documentation: `/api/docs/` (OpenAPI schema at `/api/schema/`).

## Production notes

- All settings come from environment variables (see `.env.example`).
- Logs are one JSON object per line, with a request ID. The API echoes an incoming `X-Request-ID` header or generates a new one.
- Database connections are reused for 60 seconds by default (`DB_CONN_MAX_AGE`).
- To use PgBouncer in transaction pooling mode, point `DB_HOST` and `DB_PORT` to PgBouncer and set `DB_DISABLE_SERVER_SIDE_CURSORS=1`.
- Local SQL inspection: set `DJANGO_DEBUG=1` and `ENABLE_DEBUG_TOOLBAR=1`; set `INTERNAL_IPS` to your IP.
- Gym settings are cached for 5 minutes and cleared after each settings change. Set `CACHE_BACKEND` and `CACHE_LOCATION` in `.env` (see `.env.example`).
- With `DJANGO_DEBUG=0`, `CACHE_BACKEND` must be `django.core.cache.backends.redis.RedisCache`; any non-Redis backend stops startup with an error. LocMem is allowed only when `DJANGO_DEBUG=1`, because each worker would keep its own stale copy. Never cache money balances.

## Backup and restore

Use a PostgreSQL backup of the application database (`DB_NAME`).

```bash
# Backup
pg_dump --format=custom --file=gymcms-$(date +%F).dump "$DB_NAME"

# Restore into an empty database
pg_restore --clean --if-exists --dbname="$DB_NAME" gymcms-$(date +%F).dump

# After a restore, run migrations to confirm the schema is current
venv/bin/python manage.py migrate
```

Test a restore on a test database before launch (NFR-08). Never restore over a live database without a fresh backup and the owner's approval.

## Roles

- **Admin** (`role=admin`): members, memberships, payments, attendance; also plans, payment methods, expense categories, expenses, staff accounts, reports, settings, audit log, voids and refunds.
- **Staff** (`role=staff`): members, memberships (assign, renew, upgrade, freeze, cancel), payments, receipts, attendance, payment list limited to payments they received, and own daily collection report.
- **Platform owner** (Django superuser, no tenant): `/api/platform/` creates gyms and their first admin. Gym users cannot use it.

## Test and lint

Tests use the PostgreSQL server from `.env` and Django creates a separate test database (`test_gymcms` by default, or `TEST_DB_NAME`). The database user needs the `CREATEDB` right:

```bash
venv/bin/pytest -q
venv/bin/ruff check .
```

## Phase 1 API areas

| Area | Endpoints |
| --- | --- |
| Auth | `/api/accounts/auth/*`, `/api/accounts/staff/` |
| Members | `/api/members/`, `/api/members/{id}/profile/`, `/api/members/{id}/archive/` |
| Plans | `/api/plans/`, `/api/plans/{id}/deactivate/` |
| Memberships | `/api/memberships/`, `/api/memberships/expiring/`, `/api/memberships/{id}/renew|upgrade|cancel/` |
| Billing | `/api/invoices/`, `/api/invoices/{id}/receipt/`, `/api/payments/`, `/api/payments/{id}/void|refund/` |
| Attendance | `/api/attendance/`, `/api/attendance/check-in/`, `/api/attendance/{id}/check-out/` |
| Expenses | `/api/expenses/` |
| Dashboard and reports | `/api/dashboard/`, `/api/reports/summary/` |
| Settings and audit | `/api/settings/`, `/api/audit-logs/` |
| Platform | `/api/platform/gyms/`, `/api/platform/users/` |
| Health | `/api/health/` (public readiness check) |
| Reports (extra) | `/api/reports/summary/export/` (CSV, admin), `/api/reports/staff-activity/` (admin), `/api/reports/daily-closing/` (admin) |

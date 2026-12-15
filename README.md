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

## Test and lint

Tests use in-memory SQLite, so they need no database create rights:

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

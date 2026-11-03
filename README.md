# SmartAP India — Backend

AP automation SaaS for Indian mid-market. See `docs/superpowers/specs/2026-11-02-ap-automation-saas-design.md` for the product design and `docs/superpowers/plans/` for the implementation plan series.

## Dev setup

1. `uv sync --dev`
2. `docker compose up -d db redis`
3. `uv run alembic upgrade head`
4. `uv run uvicorn app.main:app --reload`

## Tests

`uv run pytest -v` — uses database `smartap_test` (created/dropped automatically). Docker `db` service or local PostgreSQL must be running.

## Key concepts

- **Tenant isolation:** Postgres RLS. Every request sets `app.tenant_id` via `app.db.set_tenant` inside the request transaction (`app.api.deps.get_tenant_db`). Never query tenant-owned tables without it.
- **Audit log:** append-only (`audit_events`), DB trigger rejects UPDATE/DELETE. Record actions via `app.services.audit.record_audit`.
- **Auth:** JWT bearer tokens with `tenant_id`, `user_id`, `role` claims. Roles: admin, ap_team, approver, viewer.

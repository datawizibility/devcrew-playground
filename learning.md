# Learning & Discoveries

## Environment Setup & OS Quirks
- **UV Cache Junction**: On Windows, `uv` cache had an invalid junction at `C:\Users\Amit Rathi\AppData\Local\uv` pointing to uninitialized directory `D:\Caches\uv`. Initializing `D:\Caches\uv` resolved `uv` cache access.
- **Python Runtime**: `uv` manages Python 3.12 (`cpython-3.12.13-windows-x86_64-none`). All dependencies are tracked and synced via `pyproject.toml` and `uv.lock`.
- **Postgres Database**: Local service `postgresql-x64-17` runs on port 5432. Created dedicated `smartap` user with `NOSUPERUSER CREATEDB CREATEROLE` and password `'smartap'`.
  - **Critical Discovery regarding RLS & Superusers**: In PostgreSQL, `SUPERUSER` accounts always bypass Row-Level Security even when `FORCE ROW LEVEL SECURITY` is applied. Table owners who are `NOSUPERUSER` strictly honor `FORCE ROW LEVEL SECURITY`.
  - **Parameterized Session Settings**: `SET LOCAL app.tenant_id = :tid` does not accept query parameter placeholders (`$1`) in Postgres SQL wire protocol. Using `SELECT set_config('app.tenant_id', :tid, true)` allows clean parameterization within transactions.
  - **RLS Policy Cast Safety**: Using `(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)` safely handles situations where the session variable is unset or empty without throwing `invalid input syntax for type uuid: ""`.
  - **AsyncIO Connection Pools across Test Functions**: When pytest-asyncio runs async tests with session scope, configuring `NullPool` on the test database engine avoids `RuntimeError: Event loop is closed` / `AttributeError: 'NoneType' object has no attribute 'send'` caused by cached pooled connections from closed function-scoped event loops.
  - **RFC 2606 Special-Use Domains**: `email-validator` 2.x restricts `.test` domains unless `SPECIAL_USE_DOMAIN_NAMES` is unblocked.

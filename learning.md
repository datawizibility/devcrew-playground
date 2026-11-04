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

## Invoice Intake & E-Invoicing Discoveries (Plan 2)
- **Deterministic E-Invoice Priority**: IRP-signed e-invoice JSONs carry all statutory fields (IRN, Ack number, line-item HSN codes, tax splits) cryptographically signed. Deterministic parsing avoids OCR/LLM costs, achieves 100% precision, and immediately advances status to `"extracted"`.
- **Binary Content Hashing**: Computing SHA-256 digests on raw upload bytes before saving or running parsing allows instant duplicate blocking without invoking storage write I/O or DB transactions.
- **Pydantic Package Layout**: In Python packages, having both `app/schemas.py` and `app/schemas/` directory confuses the Python module loader. Organizing `app/schemas/` as a proper package with `app/schemas/__init__.py` cleanly supports modular schemas.

## AI Extraction & Template Learning Discoveries (Plan 3)
- **Per-Field Confidence vs Document Confidence**: Single-score document confidence is deceptive. An invoice might have 99% confidence on total amount but 40% on invoice number. Modeling `FieldConfidence[T]` per field allows granular human review highlighting only low-confidence boxes on the invoice UI.
- **SQLAlchemy Relationship Assignment vs Raw Adds**: In async SQLAlchemy 2.0 sessions where objects were already pre-loaded via `selectinload`, appending or replacing child records via `invoice.lines = new_lines` guarantees that the in-memory collection updates synchronously without needing a round-trip session refresh.
- **Template Learning Flywheel**: By tracking `confirmation_count` on `vendor_templates`, every human confirmation trains the cache. Once confirmed 3 times, repeat bills bypass the LLM adapter completely, lowering recurring token costs while increasing first-pass accuracy.

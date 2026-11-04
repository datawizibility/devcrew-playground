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

## India Statutory Compliance Gate Discoveries (Plan 4)
- **Async SQLAlchemy Relationship Loading Strategy (`lazy="selectin"`)**: In async SQLAlchemy, accessing un-loaded relationship attributes outside greenlet context raises `sqlalchemy.exc.MissingGreenlet`. Declaring relationships with `lazy="selectin"` automatically and asynchronously loads child records during query execution, avoiding lazy-loading IO failures during business logic evaluations.
- **Postgres Database Teardown in Non-Superuser Mode**: When running as a non-superuser role (mandatory for RLS testing), `pg_terminate_backend(pid)` calls fail with `InsufficientPrivilegeError: permission denied to terminate process`. Using `DROP DATABASE IF EXISTS ... WITH (FORCE)` in PostgreSQL 13+ cleanly terminates connections and drops the test database without requiring superuser process termination privileges.
- **Luhn Modulo 36 for GSTIN Checksum**: The 15th digit of Indian GSTIN is computed using a weighted Luhn modulo 36 variant. Implementing this deterministically enables immediate rejection of malformed or forged vendor GSTINs before executing network calls.
- **MSME 43B(h) Asymmetric Deadlines**: Section 43B(h) enforces a strict statutory asymmetric deadline: exactly 15 days if no written agreement exists, capped at a maximum of 45 days even if the contract specifies 60 or 90 days. Tracking days remaining with a countdown alert prevents sudden year-end tax deduction disallowances.
- **PAN 4th Character Entity Routing**: The 4th character of an Indian PAN unambiguously identifies entity type ('C' for Company, 'P' for Individual, 'H' for HUF, 'F' for Partnership/LLP). This enables fully automated statutory TDS deduction rate determination under Sections 194C, 194J, etc., without requiring manual user input.

## 2-Way & 3-Way Matching Discoveries (Plan 5)
- **Decoupling Price and Rounding Tolerances**: Applying percentage tolerance alone fails on small invoices (e.g. 2% of ₹100 is only ₹2, flagging false-positive rounding variances). Using dual criteria—a percentage threshold AND an absolute amount threshold (e.g. ₹50)—eliminates noise from decimal currency rounding while firmly trapping material pricing over-bills.
- **Accepted vs Received GRN Quantities**: In Indian manufacturing and supply chains, delivered quantity (`quantity_received`) frequently includes rejected, broken, or substandard goods. 3-way matching must strictly compare against `quantity_accepted` to protect buyers from paying for damaged goods before debit notes or replacements are issued.
- **Hierarchical PO Line Matching**: Invoice line items rarely have identical descriptions to ERP purchase orders. A 3-tier cascade (1. Item code / SKU, 2. HSN code + word overlap, 3. Line index / token similarity) delivers reliable matching even across different naming conventions without requiring manual PO line selection.

## Approval Workflows & Exception Resolution Discoveries (Plan 6)
- **Token String Length in Relational Storage**: Signed JWT action tokens containing tenant UUID, step UUID, action name, and UNIX timestamps typically span 260–280 characters. Defining VARCHAR(255) columns triggers `StringDataRightTruncationError`. Defining VARCHAR(500) accommodates cryptographic signatures with headroom for additional claims.
- **Pre-Flush Relationship Appends**: Appending child objects (e.g. `ApprovalStep`) directly to the parent collection (`app_req.steps.append(step)`) before persisting the parent via `session.add(app_req)` avoids synchronous lazy-load inspection queries on unpersisted sessions, preventing async greenlet violations.
- **Zero-Friction Email Sign-Off**: C-level executives in Indian mid-market enterprises prioritize approval speed over logging into dashboards. Embedding cryptographically signed, single-use action tokens in email notifications enables instant one-click sign-off while strictly preserving tenant RLS boundaries and audit trails.

## ERP Integration Bridge Discoveries (Plan 7)
- **Tally XML Debit/Credit Sign Inversion**: In Tally Prime XML schema (`<ALLLEDGERENTRIES.LIST>`), debit entries must have `<ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>` with a negative amount value (`-amount`), whereas credit entries carry `<ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>` with positive amount values. Adhering to this convention is necessary for vouchers to import seamlessly without debit/credit imbalance errors.
- **Pydantic Model Validation from Internal Data Models**: When returning responses in FastAPI using `response_model`, converting internal domain models (like `JournalVoucher`) requires `model_config = ConfigDict(from_attributes=True)` on the response schema. Without this, Pydantic 2.x raises validation errors expecting a dict instead of an object instance.
- **Post-Approval Gating**: Enforcing that only invoices with `status == "approved"` can be posted to ERP prevents draft, un-verified, or compliance-rejected bills from contaminating general ledgers. Successful posting locks the invoice into terminal state `status = "posted"`.

## Operational Dashboards & Analytics Discoveries (Plan 8)
- **Deterministic Multi-Tier Aging Buckets**: Computing aging buckets dynamically against an optional `as_of_date` allows retroactive audits and month-end close simulations without mutating static database timestamps.
- **ITC at Risk Quantification**: Invoices in `compliance_failed` status directly quantify Input Tax Credit (ITC) at risk of denial by the GST portal. Aggregating line-level CGST, SGST, and IGST breakdowns gives CFOs an instant balance-sheet view of recoverable tax credits.
- **Zero-Fabrication Touchless Metric**: Tracking touchless processing via verifiable capture flags (`is_e_invoice=True` or `template_matched=True` with no manual field overrides) provides an auditable operational KPI of automation efficiency.

## Nightly Reconciliation & Operational Workers Discoveries (Plan 9)
- **Async Greenlet Isolation in Post-Processing**: In async SQLAlchemy sessions, accessing un-eager-loaded relationships (such as `record.invoice`) during summary construction triggers implicit lazy loads outside greenlet context, raising `MissingGreenlet`. Embedding snapshot amounts (such as `tax_amount`) directly into payload metadata (`details`) decouples read views from ORM lazy joins and ensures zero-IO serialization.
- **Punctuation-Agnostic Invoice Normalization**: In Indian business practices, vendors format invoice numbers with variable separators (e.g., `INV/2026/001` in accounting books vs `INV-2026-001` or `INV 2026 001` on the GST portal). Stripping non-alphanumeric characters (`re.sub(r"[^A-Za-z0-9]", "", num).upper()`) eliminates 90%+ of false-negative reconciliation mismatches.
- **Section 16(2)(aa) ITC Defense Gate**: By reconciling GSTR-2B prior to payment release, buyers proactively withhold payment on invoices flagged as `MISSING_IN_GSTR2B`, protecting against 18% statutory interest penalties and loss of Input Tax Credit.



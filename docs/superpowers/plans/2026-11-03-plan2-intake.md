# SmartAP India — Plan 2: Invoice Capture & Storage Implementation Plan

**Goal:** Implement the invoice capture and storage system: pluggable object storage (local/S3), deterministic IRP e-invoice JSON parser, duplicate detection (content hash + metadata), multi-tenant invoice & document models with Postgres RLS, and intake REST APIs (`/invoices/upload`, `/invoices/json`, `/invoices`).

**Architecture:**
- Python 3.12 + FastAPI monorepo backend (`app/`)
- Multi-channel intake handling PDF, PNG, JPEG, and IRP-signed e-invoice JSON
- Deterministic parser for e-invoices directly extracting lines, IRN, QR code, and taxes with 100% confidence
- SHA-256 content hashing for instant duplicate blocking at intake
- PostgreSQL RLS tenant isolation on `invoices`, `documents`, and `invoice_lines`
- Storage service supporting local filesystem storage in dev and S3-compatible storage in production
- All actions audited via `record_audit`

---

## Tasks Breakdown

- **Task 1: Storage Service & Configuration**
  - Files: `app/services/storage.py`, settings update in `app/config.py`, `tests/test_storage.py`
  - Functionality: Upload, retrieve, and generate access URLs for uploaded documents.
- **Task 2: Deterministic IRP E-Invoice Parser**
  - Files: `app/services/e_invoice.py`, `tests/test_einvoice.py`, sample IRP payload fixture
  - Functionality: Parse standard Indian IRP JSON (schema version 1.1 / NIC standard), extract IRN, Ack, Seller/Buyer GSTINs, and line items.
- **Task 3: Models & Database Migration (Invoices, Documents, Invoice Lines)**
  - Files: `app/models/invoice.py`, `app/models/document.py`, `alembic/versions/0004_invoices_documents.py`, `tests/test_invoice_models.py`
  - Functionality: Tables with `FORCE ROW LEVEL SECURITY`, tenant isolation policy, relationships.
- **Task 4: Duplicate Detection Service**
  - Files: `app/services/duplicate.py`, `tests/test_duplicate.py`
  - Functionality: Exact content hash duplicate check and metadata-based duplicate check.
- **Task 5: Invoice Intake API & Routes**
  - Files: `app/schemas/invoice.py`, `app/api/routes/invoices.py`, wire to `app/main.py`, `tests/test_invoices.py`
  - Functionality: `POST /invoices/upload` (multipart), `POST /invoices/json`, `GET /invoices`, `GET /invoices/{id}`, `GET /invoices/{id}/document`.
- **Task 6: Full Suite Verification & Progress Documentation**
  - Update `PROGRESS.md`, `README.md`, `walkthrough.md`, `learning.md`, `log_changes.md`, `chat_history.md`.

# SmartAP India — Architectural Walkthrough

## 1. System Vision & Overview
**SmartAP India** is a multi-tenant Accounts Payable (AP) automation SaaS tailored specifically for Indian mid-market enterprises (₹50k–2L/month ACV). It automates the complete lifecycle:
**Intake → Extraction → Indian Statutory Compliance Gate → 2/3-Way Matching → Approval Workflows → ERP Posting**.

### The Core Moat
Unlike global tools (Stampli, Tipalti) that lack Indian statutory compliance, and Indian legacy tools (Clear, TYASuite) that have cumbersome UX and rigid rules, SmartAP India embeds a **native Indian Compliance Gate directly into the invoice processing pipeline**.

---

## 2. Technical Stack
- **Backend**: Python 3.12 + FastAPI (async, typed)
- **Database**: PostgreSQL 16 with Row-Level Security (RLS) enforcing tenant isolation at the DB layer
- **Async Workers**: Redis 7 + ARQ
- **ORM / Migrations**: SQLAlchemy 2.0 (asyncpg) + Alembic
- **Document Store**: S3-compatible object storage (AWS S3 / MinIO / Local filesystem adapter)
- **AI Extraction**: Multi-model LLM adapter (Gemini primary, fallback to GPT-4o / Claude) with learned vendor template caching
- **Deterministic E-Invoice Engine**: Zero-OCR parser for NIC/IRP-signed JSON schema
- **Frontend**: Next.js + TypeScript (invoice-centric split-pane workspace)

---

## 3. Implemented Modules (Phases 1, 2, & 3)

### A. Multi-Tenant Foundation & Security (Phase 1)
- Tenant isolation enforced via PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY`) with session variable `app.tenant_id`.
- Tenant-scoped role-based access control (admin, ap_team, approver, viewer).
- Immutable audit log (`audit_events`) guarded by PostgreSQL triggers preventing any `UPDATE` or `DELETE`.
- Vendor management with statutory fields: GSTIN, PAN, and MSME Udyam registration.

### B. Invoice Capture & Storage (Phase 2)
- **Pluggable Storage Layer**: Local storage adapter and S3-compatible interface (`StorageBackend`).
- **Duplicate Prevention**: SHA-256 binary content hashing at upload blocks duplicate files instantly with HTTP 409 Conflict; metadata checking guards against duplicate invoice numbers.
- **Deterministic E-Invoice Processing**: Validates NIC/IRP standard JSONs and extracts line items, taxes (CGST, SGST, IGST), IRN, and QR code deterministically with 100% confidence, auto-associating or registering the vendor.
- **Intake Endpoints**:
  - `POST /invoices/upload`: Multipart upload for PDFs, images, and e-invoice JSONs.
  - `POST /invoices/json`: Direct API ingestion for e-invoices.
  - `GET /invoices`: Paginated and status-filtered listing scoped by RLS.
  - `GET /invoices/{id}`: Detailed view including invoice lines and linked documents.
  - `GET /invoices/{id}/document`: Direct file download from storage.

### C. AI Extraction & Confidence Scoring (Phase 3)
- **FieldConfidence Modeling**: Every extracted header field and line item carries a typed value and calibrated confidence score (0.0 to 1.0).
- **Multimodal LLM Adapter**: Provider-agnostic `BaseLLMClient` protocol supporting `MockLLMClient`, `GeminiLLMClient`, and `OpenAILLMClient`.
- **Vendor Template Cache**: `VendorTemplate` records repeat vendor layouts. After 3 human confirmations, a layout becomes trusted, bypassing LLM processing.
- **Human Review Queue Routing**: Invoices with any core field below confidence threshold (0.85) automatically route to `status="needs_review"`; high-confidence invoices proceed directly to `status="extracted"`.
- **Extraction APIs**:
  - `POST /invoices/{id}/extract`: Executes multimodal extraction pipeline.
  - `GET /invoices/{id}/extracted-data`: Returns per-field confidence metadata.
  - `POST /invoices/{id}/confirm`: Allows human approvers to confirm or correct fields, advancing status and incrementing vendor template learning count.

### D. Native India Compliance Gate (Phase 4)
- **GSTN Verification & Luhn-36 Checksum**: Real-time validation of supplier GSTIN status (`ACTIVE`, `CANCELLED`, `SUSPENDED`), entity registration type, and 15th-character modulo 36 check digit.
- **Place of Supply (POS) & Tax Component Routing**: Cross-checks supplier GSTIN state vs recipient GSTIN state:
  - Intra-state (same state code): Enforces CGST + SGST (blocks if IGST charged).
  - Inter-state (differing state codes): Enforces IGST (blocks if CGST or SGST charged).
- **IRP e-Invoice Authenticity**: Validates 64-character hexadecimal IRN SHA-256 strings and verifies registration against IRP portal.
- **MSME Section 43B(h) Protection Engine**:
  - Automatically identifies Udyam-registered Micro & Small enterprise suppliers.
  - Computes statutory deadlines: 15 days (unwritten agreement) vs max 45 days (written agreement).
  - Calculates live countdowns and flags warnings/breaches before year-end tax deduction disallowance occurs.
- **Statutory TDS Engine**:
  - Entity classification derived from 4th character of PAN (Company, Individual, HUF, Firm, Trust, etc.).
  - Rate lookup across sections: 194C, 194J, 194I, 194Q, and Section 393 ready (Income Tax Act 2025).
  - Automatic 20% higher deduction under Section 206AA for missing/invalid PAN.
  - Section 197 lower/nil withholding certificate support.
- **Compliance Gate Runner & APIs**:
  - Evaluates all active tenant rules; any `BLOCK` failure immediately transitions invoice to `status="compliance_failed"`, preventing further matching or posting.
  - Clean passes advance invoice to `status="compliance_passed"`.
  - Immutable audit logging for each evaluation run.
  - Endpoints:
    - `POST /invoices/{id}/check-compliance`: Run compliance gate.
    - `GET /invoices/{id}/compliance-results`: Retrieve detailed check breakdown and evidence.
    - `POST /compliance/rules`: Configure rule parameters and severity (BLOCK vs WARN).
    - `GET /compliance/rules`: List tenant-specific compliance rules.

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
- **Document Store**: S3-compatible object storage (AWS S3 / MinIO)
- **AI Extraction**: Multi-model LLM adapter (Gemini primary, fallback to GPT-4o / Claude) with learned vendor template caching
- **Frontend**: Next.js + TypeScript (invoice-centric split-pane workspace)

---

## 3. Core Processing Pipeline
1. **Intake**: Multi-channel (email inboxes, drag-and-drop, REST API, SFTP). Supports PDF, scanned images, and deterministic parsing of IRP-signed e-invoice JSONs.
2. **Extraction**: Hybrid LLM + template cache extraction generating structured invoice header and line items with confidence scores.
3. **India Compliance Gate**: Non-negotiable statutory validation:
   - Live GSTIN validation via GSTN
   - IRN + QR code cryptographic validation against IRP
   - PAN & MCA checks
   - TDS rate tables (supporting ITA 2025 renumbering / Section 393)
   - MSME 43B(h) payment window tracking (15/45-day countdowns)
   - Multi-GSTIN supply routing
4. **Matching Engine**: Line-level 2-way (Invoice↔PO) and 3-way (Invoice↔PO↔GRN) matching with vendor-specific tolerance thresholds.
5. **Approval Routing**: Multi-step rule-based routing with email approval support and immutable audit tracking.
6. **ERP Integration**: Connector SDK featuring a generic CSV/REST bridge and native SAP Business One Service Layer connector.
7. **Nightly Automation**: GSTR-2B ITC reconciliation, MSME breach warnings, and TDS threshold alerts.

---

## 4. Multi-Tenant Security & Isolation
- Every tenant-owned table implements `tenant_id UUID NOT NULL` referencing `tenants`.
- Postgres Row-Level Security (`FORCE ROW LEVEL SECURITY`) bound to session variable `app.tenant_id`.
- Application queries execute through an unprivileged DB role (`smartap_app`).
- Comprehensive, append-only `audit_events` table protected against mutation/deletion via DB-level triggers.

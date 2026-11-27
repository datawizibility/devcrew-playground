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

## 3. Implemented Modules (Phases 1 through 9)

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

### E. 2-Way & 3-Way Matching Engine (Phase 5)
- **Purchase Order & Goods Receipt Tracking**:
  - Ingestion and tracking of Purchase Orders (`purchase_orders`, `purchase_order_lines`) and Goods Receipt Notes (`goods_receipts`, `goods_receipt_lines`).
  - Itemized tracking of `quantity_received`, `quantity_accepted`, and `quantity_rejected`.
- **Line-Level 2-Way Matching (Invoice ↔ PO)**:
  - Matches invoice lines to PO lines using item code, HSN code, or description.
  - Price variance check against configurable percentage tolerance and absolute amount threshold.
  - Quantity variance check against PO authorized quantities.
  - Tax rate variance check against PO tax rates.
- **Line-Level 3-Way Matching (Invoice ↔ PO ↔ GRN)**:
  - Validates invoiced quantities against actual accepted warehouse quantities (`quantity_accepted`).
  - Automatically flags `UNRECEIVED_GOODS` or partial shipments before payment authorization.
- **Tolerances & Non-PO Handling**:
  - Tenant and vendor-specific tolerances (`matching_tolerances`): price % tolerance, quantity % tolerance, and absolute rounding threshold.
  - Automatic detection and routing for Non-PO invoices (`match_type="NON_PO"`).
- **Matching Pipeline Runner & Endpoints**:
  - `POST /purchase-orders` & `GET /purchase-orders`: Ingest and retrieve tenant POs.
  - `POST /goods-receipts` & `GET /goods-receipts`: Ingest and retrieve tenant GRNs.
  - `POST /invoices/{id}/match`: Run 2-way or 3-way matching engine.
  - `GET /invoices/{id}/match-result`: Fetch full matching breakdown and line item variances.
  - `POST /matching/tolerances`: Configure tenant and vendor matching tolerances.
  - Automatic invoice status transition: `status="matched"` on success, `status="matching_failed"` on variance/unmatched.
  - Immutable audit logging for each matching run.

### F. Approval Workflows & Exception Resolution (Phase 6)
- **Configurable Multi-Tier Approval Policies**:
  - Threshold-based tiering (`approval_policies` and `approval_rules`): Amount boundaries (`min_amount`, `max_amount`), priority ordering, and role-based assignments.
  - Sequential step chains (e.g. L1 AP Lead $\to$ L2 Department Head $\to$ L3 CFO).
- **Approval Instance Lifecycle**:
  - `POST /invoices/{id}/submit-for-approval`: Automatically evaluates tenant policies, generates sequential `ApprovalStep` records, and updates `invoice.status = "pending_approval"`.
  - Cryptographically signed action tokens generated per step (`action_token`) for remote/email sign-off.
- **One-Click Tokenized Action Execution**:
  - `POST /approval-tokens/{token}/execute`: Allows designated executive approvers to approve or reject directly from notification emails without authenticating into the web portal.
  - Validates HMAC signature, enforces expiry, and isolates RLS tenant context safely.
- **Decision Execution & Rejection Handling**:
  - `POST /approval-steps/{id}/action`: Authenticated multi-step sign-off.
  - Advancing steps updates `request.current_step_number`.
  - On final approval: `invoice.status = "approved"`, `request.status = "APPROVED"`.
  - On any rejection: Terminates workflow, records rejection reason, sets `invoice.status = "rejected"`.
  - `GET /invoices/{id}/approval-status`: Live status and step tracking.
  - Immutable audit logs recorded for every step transition and final decision.

### G. ERP Integration Bridge (Phase 7)
- **Double-Entry AP Journal Voucher Generation**:
  - Automatically computes balanced accounting entries:
    - **Debits**: Expense / Asset Ledger (`taxable_amount`), Input Tax Credits (`Input CGST`, `Input SGST`, `Input IGST`).
    - **Credits**: `TDS Payable - Sec <section>` (Withholding tax deductions), Vendor Accounts Payable Ledger (`net_payable = total - tds`).
  - Verifies zero-variance balance integrity ($\sum \text{Debits} = \sum \text{Credits}$).
- **Pluggable Multi-ERP Adapters**:
  - `GenericJsonAdapter`: Standard JSON schema for custom middleware / webhook integrations.
  - `GenericCsvAdapter`: Multi-column accounting CSV export for manual batch uploads.
  - `TallyPrimeAdapter`: Produces valid Tally XML `<TALLYMESSAGE>` purchase voucher structures with sign-inverted debit/credit amount tags.
  - `SapBusinessOneAdapter`: Builds SAP B1 Service Layer REST payloads for `PurchaseInvoices` with itemized `DocumentLines` and tax codes.
- **Posting Lifecycle & Gating**:
  - Strictly enforces that only invoices in `status="approved"` can be posted.
  - On successful posting: transitions `invoice.status = "posted"` and saves remote `erp_reference`.
  - Records an immutable audit log (`invoice.posted_to_erp` or `invoice.erp_posting_failed`).
- **REST Endpoints**:
  - `POST /erp/configs` & `GET /erp/configs`: Manage tenant ERP connection settings.
  - `GET /invoices/{id}/journal-preview`: Preview balanced double-entry vouchers prior to ERP sync.
  - `POST /invoices/{id}/post-to-erp`: Trigger ERP sync and status transition.
  - `GET /invoices/{id}/erp-posting`: Query historical posting attempt logs.

### H. Operational Dashboards & Analytics (Phase 8)
- **AP Queue Pipeline Analytics**:
  - Real-time aggregation of invoice counts and monetary liability grouped across all 11 lifecycle statuses (`intake`, `needs_review`, `extracted`, `compliance_failed`, `compliance_passed`, `matching_failed`, `matched`, `pending_approval`, `approved`, `posted`, `rejected`).
  - Total invoices count and total outstanding payable liability (excluding rejected invoices).
  - Touchless processing rate calculation: tracks proportion of invoices captured via e-invoices or learned vendor templates with zero manual intervention.
- **5-Tier Financial Aging Summary**:
  - Computes accounts payable aging relative to current date or an arbitrary `as_of_date`:
    - `0_15_days`: Current liabilities.
    - `16_30_days`: Standard payment cycle.
    - `31_45_days`: Approaching statutory limits.
    - `46_60_days`: Overdue liabilities.
    - `over_60_days`: Long outstanding overdue balances.
  - Summarizes invoice counts and total payable value per aging tier.
- **Indian Statutory Compliance Analytics**:
  - **MSME 43B(h) Countdown Monitor**:
    - Evaluates payment countdown for Micro & Small enterprises.
    - Segregates liability into `breached` (past due date, immediate disallowance risk), `warning` (<= 7 days remaining), and `safe` (> 7 days remaining).
    - Summarizes total MSME liability at risk.
  - **Input Tax Credit (ITC) at Risk**:
    - Aggregates CGST, SGST, IGST, and total GST tax credits associated with invoices failing statutory compliance (e.g. inactive supplier GSTINs or POS misclassifications).
  - **TDS Quarterly Breakdown**:
    - Summarizes statutory withholding amounts and invoice counts grouped by section code (`194C`, `194J`, `194I`, `194Q`, `SEC_393`).
- **REST Endpoints**:
  - `GET /analytics/overview`: Real-time queue summary, total payable, and touchless processing percentage.
  - `GET /analytics/aging`: 5-tier financial aging breakdown with optional `as_of_date` query filter.
  - `GET /analytics/compliance`: Indian statutory dashboards covering MSME 43B(h) countdowns, ITC-at-risk, and TDS quarterly withholding.

### I. Nightly Reconciliation & Operational Workers (Phase 9)
- **GSTR-2B ITC Auto-Reconciliation**:
  - Data ingestion of native GSTN B2B statements (`gstr2b_entries`) with alphanumeric invoice number normalization (`INV/2026/001` $\leftrightarrow$ `INV2026001`).
  - 4-way automated reconciliation against internal AP purchase invoices comparing Supplier GSTIN, normalized Invoice Number, and statutory tax splits (CGST, SGST, IGST).
  - Categorization into audit buckets:
    - `EXACT_MATCH`: 100% agreement on numbers and tax values (within ₹1 rounding allowance); claims ITC under Section 16(2)(aa).
    - `AMOUNT_MISMATCH`: Tax values differ between books and GSTR-2B portal; flags ITC at risk.
    - `MISSING_IN_GSTR2B`: Present in internal books but unfiled by supplier on GST portal (withhold payment / alert vendor).
    - `MISSING_IN_BOOKS`: Present in GSTR-2B portal but missing from internal AP books (unrecorded liability / misplaced invoice).
- **MSME 43B(h) Statutory Escalation Scanner**:
  - Proactive compliance scan evaluating countdowns across all pending invoices from Micro & Small suppliers.
  - Identifies invoices with $\le 7$ days remaining (`WARNING`) and expired payment deadlines (`BREACHED`) with calculated income tax disallowance exposure.
  - Generates immutable audit logs on scan execution.
- **Consolidated Batch Runner**:
  - `run_nightly_ops_batch`: Orchestrates automated nightly sweep combining GSTR-2B ITC reconciliation and MSME escalation checks.
- **REST Endpoints**:
  - `POST /reconciliation/gstr2b/upload`: Ingest GSTR-2B JSON statements.
  - `POST /reconciliation/run`: Trigger automated 4-way reconciliation sweep against internal purchase register.
  - `GET /reconciliation/summary`: Fetch ITC reconciliation summary, breakdown, and eligible vs at-risk tax amounts.
  - `POST /reconciliation/msme-escalate`: Trigger statutory MSME Section 43B(h) warning/breach escalation scan.

---

## 4. Production Hardening & Security Architecture (QC Remediation)

### A. Approval RBAC, Concurrency & Token Protection
- **Role-Based Execution**: `execute_step_action` validates `actor_role` matching the step's `approver_role` (or `admin`), blocking unauthorized viewers.
- **Row-Level Concurrency Locks**: Workflow steps and request records are acquired using `with_for_update()` to prevent race conditions during concurrent approval/rejection submissions.
- **Token Redaction & Cryptographic Action Binding**: `action_token` is redacted from API read models for unauthorized users. The token signs the permitted action directly into the JWT payload, strictly prohibiting payload overrides.
- **Sequential Step Integrity**: Steps must be decided in strictly increasing `step_number` order; final invoice status flips to `approved` only when the highest tier step completes.

### B. Accounting Integrity & ERP Double-Posting Guards
- **Partial Unique Index & Status Gating**: A partial unique index on `erp_postings (tenant_id, invoice_id)` where `status = 'SUCCESS'` prevents duplicate vouchers. Posting requires `invoice.status == "approved"`.
- **Automatic Round Off Balancing**: Itemized lines vs header drift up to ₹1.00 is automatically balanced into a dedicated "Round Off" ledger debit/credit entry. Variances exceeding ₹1.00 reject before posting.
- **Tally XML Sanitization**: Special XML characters (`&`, `<`, `>`, `"`) in vendor names or descriptions are escaped to ensure valid Tally Prime XML import.

### C. Statutory Precision & Compliance Activation
- **Live POS Tax Routing**: Recipient GSTIN is dynamically extracted across OCR metadata (`header.buyer_gstin.value`), e-invoice JSON (`BuyerDtls.Gstin`), and direct headers, activating intra-state (CGST+SGST) vs inter-state (IGST) checks on 100% of invoices.
- **TDS Threshold Exemption**: Statutory thresholds (e.g., ₹30,000 for 194C/194J) are enforced. Invoices below threshold incur ₹0.00 TDS withholding while logging an auditable pass. Tenant rate tables are dynamically queried.
- **Statutory MSMED 15-Day Default**: Section 15 default is set to 15 days unless affirmative written agreement metadata exists, capping written terms at 45 days.

### D. Multi-Tenant Database & Deployment Isolation
- **Non-Superuser Runtime Role**: The application connects to PostgreSQL using the unprivileged `smartap_app` role (`NOSUPERUSER`), ensuring PostgreSQL strictly enforces `FORCE ROW LEVEL SECURITY`.
- **Lifespan Startup Assertions**: Application boot verifies that the database connection is non-superuser (`is_superuser == 'off'`) and guards against committed default JWT secret keys in production environments.
- **Defense-in-Depth Scoping**: All invoice queries explicitly filter by `where(Invoice.tenant_id == auth.tenant_id)` in addition to database-level RLS policies.
- **Upload Hardening**: Enforces 25MB maximum upload size limit, validates allowed MIME/extension types, and attaches security headers (`X-Content-Type-Options: nosniff`, `Content-Disposition: attachment` for non-preview files).

### E. Automated Email Ingestion Engine
- **Touchless Mailbox Monitoring**: Polls enterprise AP mailboxes (`invoices@company.com`) via secure IMAP4 SSL (Port 993).
- **MIME & Attachment Routing**: Parses multipart RFC 822 messages, isolating valid invoice attachments (PDFs, TIFFs, PNGs, and NIC e-invoice JSONs) while ignoring tracking pixels and signature images.
- **Immediate Statutory Execution**: Every inbound invoice attachment computes SHA-256 binary hash, deduplicates against the ledger, registers the vendor, and immediately executes the 5-point Indian statutory compliance gate before human intervention.
- **Live Ingestion Feed**: Interactive UI tab enables AP teams to simulate supplier emails, trigger mailbox polls, and directly inspect ingested bills.

### F. Maker-Checker Segregation of Duties & RBAC Matrix
- **Segregation of Duties Enforcement**: In accordance with internal financial control standards, an invoice submitter cannot approve their own invoice unless they possess the `admin` role.
- **Action Token Masking**: One-click JWT action tokens are never returned to submitters upon submission or status checks; tokens are visible only to designated step approvers and administrators.
- **Centralized State Machine**: Status transitions are strictly guarded via `can_transition` and `assert_can_transition`. Locked statuses (`pending_approval`, `approved`, `posted`, `rejected`) cannot be regressed by matching runners or compliance checks.
- **API RBAC Matrix**: All mutating endpoints enforce `require_role`, restricting viewer permissions to read-only queries.





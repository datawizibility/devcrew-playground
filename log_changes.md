# Log Changes

## [2026-11-27] - Workflow Security, Maker-Checker Segregation of Duties & RBAC Matrix Hardening
- **Segregation of Duties (C1)**: Enforced Maker-Checker invariant in `app/services/workflow/engine.py` (`execute_step_action`). Submitter cannot approve their own invoice unless they are an admin. Action tokens (`action_token`) are strictly masked and redacted from submitters at submission and in `GET /invoices/{id}/approval-status` (`app/api/routes/approvals.py`). Only designated approvers and administrators can view action tokens.
- **Cancelled Step Invalidation (C2)**: Enforced `request.status == "PENDING"` assertion on step execution and marked superseded steps `CANCELLED` when an invoice is resubmitted for approval, preventing stale step replay and double-approval vulnerabilities.
- **Invoice State Machine Hardening (C3)**: Built centralized transition table and locked status checks in `app/services/state_machine.py`. Guarded `app/services/compliance/runner.py`, `app/services/matching/runner.py`, and `app/services/extraction.py` against status regressions on locked invoices (`"pending_approval"`, `"approved"`, `"posted"`, `"rejected"`).
- **Comprehensive RBAC Matrix (C5, M11)**: Applied `require_role` across all mutating endpoints in `app/api/routes/` (`invoices.py`, `extraction.py`, `compliance.py`, `matching.py`, `approvals.py`, `erp.py`, `reconciliation.py`, `vendors.py`, `inbound_email.py`). Added `finance_lead` to `VALID_ROLES` in `app/models/user.py` and validated `approver_role` in `app/schemas/workflow.py`.
- **Honest Integrations (C4, H1)**: Added strict live portal assertions in production environments (`settings.environment not in ("dev", "test")`), truthful `evidence` source tagging ("mock_sandbox" vs "live_gstn_portal" / "live_irp_portal"), real HTTP dispatch in Tally/SAP adapters when URLs are configured, and simulation tagging in dev/test.
- **Automated Verification**: Authored 5 new regression tests in `tests/test_qc_hardening_v2.py`. Re-verified full test suite: **114 passed, 0 failed, 0 skipped in 44.37s** with 100% clean Ruff lint and format.

## [2026-11-05] - Automated Email Ingestion Engine & Live Portal Tab
- **Automated Email Intake (`app/services/email_ingestion.py`)**: Built IMAP mailbox intake engine supporting polling from `invoices@company.com`, multi-part MIME parsing, attachment filtering (PDF, PNG, JPG, JSON), SHA-256 duplicate checks, automatic vendor GSTIN matching, and automatic invocation of the Indian Statutory Compliance Gate.
- **Inbound Email API Routes (`app/api/routes/inbound_email.py`)**: Exposed `POST /inbound-email/poll-now`, `POST /inbound-email/simulate`, and `POST /inbound-email/webhook` enabling external email providers or direct simulation.
- **Web Portal Email Ingestion Tab (`app/static/portal.html`)**: Added dedicated `📧 Email Ingestion` tab with IMAP connection monitoring, live simulation triggers (`⚡ Simulate Supplier E-Invoice` & `📄 Simulate Supplier PDF Bill`), and an inbound email activity feed with direct deep-links to the Invoice Workspace.
- **Automated Test Suite (`tests/test_email_ingestion.py`)**: Authored 3 comprehensive async test cases covering PDF attachments, signed e-invoice JSON attachments, and simulate REST API with 100% pass rate (109 passed overall).


## [2026-11-05] - Interactive File Upload Dropzone Activated
- **UI File Upload (`commit 317626b`)**: Replaced static upload container with an interactive drag-and-drop file uploader connected to `<input type="file">`. Implemented automatic background authentication against `/tenants/bootstrap`, live document posting to `/invoices/upload` with FormData, and automatic compliance gate execution. Added 1-click test buttons (`⚡ Try Sample E-Invoice` and `📄 Try Scanned Bill`) for instant browser testing.


## [2026-11-04] - Enterprise AP Operations Web Application Launched
- **Web Portal UI (`commit 99309ba`)**: Built and mounted a full-fledged enterprise Accounts Payable web application at `GET /` and `GET /app` (`app/static/portal.html`). Provides an interactive split-pane invoice review workspace, live statutory compliance status cards, 5-tier AP aging visualizations, GSTR-2B ITC reconciliation views, Tally Prime XML export viewer, and an interactive 1-click end-to-end demo runner.


## [2026-11-04] - User & Operations Manual Authored
- **USER_MANUAL.md (`commit d816043`)**: Authored comprehensive operations guide detailing system overview, user roles, 8-step AP lifecycle tutorial with Swagger UI / curl walkthroughs, Indian statutory compliance checks, 3-way matching, multi-tier approvals, ERP posting, GSTR-2B reconciliation, and troubleshooting.


## [2026-11-04] - Independent Quality Control & Production Hardening Completed
- **Phase 1: Approval & Authorization (C1, C2, C3) (`commit 360e008`)**:
  - Enforced RBAC check (`approver_role == actor_role or actor_role == 'admin'`) in `workflow/engine.py` and added `require_role` dependency in `api/deps.py`.
  - Added unique constraint on `approval_rules (policy_id, step_number)` in migration `0011_approval_rules_unique_step.py`.
  - Added row-level locking (`with_for_update()`) on `ApprovalRequest` to eliminate approval race conditions.
  - Enforced sequential step progression (`current_step_number`) preventing out-of-order execution.
  - Redacted `action_token` from `ApprovalStepRead` for unauthorized users and cryptographically bound token actions, rejecting request payload overrides.
  - Verified in `tests/test_workflow_security.py` (4 tests passing).
- **Phase 2: Data Integrity & Ledger Guards (C4, C5) (`commit 9cb9477`)**:
  - Scoped GSTR-2B reconciliation runs and purge queries strictly by `tenant_id` AND `filing_period` in migration `0012_reconciliation_period_and_erp_guards.py`.
  - Added partial unique index on `erp_postings (tenant_id, invoice_id)` where `status = 'SUCCESS'` preventing duplicate ERP vouchers.
  - Restricted ERP posting eligibility strictly to `invoice.status == 'approved'`.
  - Implemented automatic double-entry "Round Off" ledger balancing ($\le ₹1.00$) in `app/services/erp/journal.py` and blocked unbalanced postings.
  - Added XML entity escaping in `TallyPrimeAdapter` preventing XML injection from vendor names with ampersands.
  - Verified in `tests/test_qc_recon_erp.py` (3 tests passing).
- **Phase 3: Statutory Routing & Tax Precision (C6, C7) (`commit 800cbaf`)**:
  - Implemented `resolve_recipient_gstin` dynamically parsing recipient GSTIN across OCR metadata, e-invoice JSON, and request headers, activating the POS tax routing check (intra-state CGST+SGST vs inter-state IGST).
  - Enforced statutory TDS threshold exemptions (₹30,000 for 194C/194J), yielding ₹0.00 TDS on sub-threshold bills.
  - Made TDS section routing dynamic with fallback to tenant-configured `TdsRateTable`.
  - Verified in `tests/test_qc_compliance.py` (3 tests passing).
- **Phase 4: Matching Precision & Layout Learning (C8, C9, Important 4 & 8) (`commit 18e94c7`)**:
  - Eliminated arbitrary blind fallbacks (`po_lines[0]`, `[grn_lines[0]]`) in 3-way matching engine.
  - Added line consumption tracking (`consumed_po_line_ids`, `consumed_grn_line_ids`) to eliminate cumulative over-billing.
  - Fixed price tolerance logic from `AND` to `OR` and added zero-price guard against free PO items.
  - Fixed tolerance resolution in `matching/runner.py` with prioritized vendor/tenant query ordering, eliminating `MultipleResultsFound`.
  - Protected vendor template learning against bad overrides by decrementing confirmation counts on manual corrections.
  - Verified in `tests/test_qc_matching_extraction.py` (3 tests passing).
- **Phase 5: Environment & Migration Discipline (C10, C11, C12) (`commit dd16486`)**:
  - Configured non-superuser application connection (`smartap_app`) with schema grants in migration `0013_security_grants.py` and `scripts/init_db.sql`.
  - Added application startup lifespan assertions for non-superuser database connection and production JWT secret guards.
  - Added Defense-in-Depth tenant filtering (`Invoice.tenant_id == auth.tenant_id`) across invoice listing and detail routes.
  - Added HTTP 422 Unprocessable Content exception handling for malformed e-invoices.
  - Implemented real multimodal HTTP API adapters for Gemini and OpenAI when API keys are configured.
  - Synchronized ORM declarative models with database schema across 17 tables, eliminating Alembic column drop drift.
  - Verified in `tests/test_qc_env_drift.py` (2 tests passing).
- **Phase 6: Operational & Security Hardening (Important 1, 2, 9) (`commit d167c91`)**:
  - Enforced 25MB file upload limit (HTTP 413) and MIME type / extension validation (HTTP 400).
  - Added security headers (`X-Content-Type-Options: nosniff`) and safe `Content-Disposition` (attachment vs inline) for document downloads.
  - Added state machine precondition guards blocking status regression on approved or posted invoices across compliance and matching runners.
  - Set default MSME agreement status to `has_written_agreement=False` (15 days statutory limit under Section 15 MSMED Act 2006).
  - Verified in `tests/test_qc_hardening.py` (4 tests passing).
- **Full Test Suite Status**: **106 passing tests in 29.83s (100% green, 0 failures, 0 skips, Ruff 100% clean)**.

## [2026-11-04] - End-to-End Quality Control & Full System Audit Completed
- **Full AP Lifecycle Journey Verification (`commit 7b547db`)**: Added `tests/test_e2e_journey.py` chaining the entire capture-to-post and compliance pipeline in a single continuous multi-step journey (Tenant Bootstrap $\to$ MSME Vendor Creation $\to$ PO/GRN Ingestion $\to$ E-Invoice Intake $\to$ Indian Compliance Gate $\to$ 3-Way Line Matching $\to$ Multi-Tier Signed Action Token Approval $\to$ Double-Entry Journal Voucher $\to$ Tally Prime ERP Posting $\to$ Financial Aging & Compliance Dashboards $\to$ GSTR-2B ITC Auto-Reconciliation $\to$ Immutable Audit Events).
- **Codebase Standardization & Lint Rules (`commit ff280c8`)**: Standardized all 140 source and test files using Ruff (`ruff check --fix` and `ruff format`), added tailored ignore patterns for FastAPI parameter dependency injection and ORM relationship forward references.
- **Full Test Suite Status**: 87 passing tests in 53.90s (100% green, 0 failures, 0 skips).

## [2026-11-04] - Plan 9: Nightly Reconciliation & Operational Workers Completed
- **Plan 9 Task 1 (`commit 30ee004`)**: Added `Gstr2bEntry` and `ReconciliationRecord` models with Alembic migration `0010_reconciliation.py` enforcing Postgres RLS. Verified in `tests/test_reconciliation_models.py`.
- **Plan 9 Task 2 (`commit 9048624`)**: Implemented native GSTN GSTR-2B parser, fuzzy alphanumeric invoice number normalizer (`normalize_invoice_number`), and automated 4-way matching engine (`run_gstr2b_reconciliation`) categorizing into `EXACT_MATCH`, `AMOUNT_MISMATCH`, `MISSING_IN_GSTR2B`, and `MISSING_IN_BOOKS`. Verified in `tests/test_reconciliation_engine.py`.
- **Plan 9 Task 3 (`commit 94b2868`)**: Implemented MSME Section 43B(h) statutory escalation scanner (`scan_msme_escalations`) identifying countdown warnings ($\le 7$ days) and breaches, and nightly batch orchestrator (`run_nightly_ops_batch`). Verified in `tests/test_reconciliation_worker.py`.
- **Plan 9 Task 4 (`commit 1e87b74`)**: Built reconciliation REST APIs (`POST /reconciliation/gstr2b/upload`, `POST /reconciliation/run`, `GET /reconciliation/summary`, `POST /reconciliation/msme-escalate`) and registered router in `app/main.py`. Verified in `tests/test_reconciliation_api.py`.
- **Plan 9 Task 5**: Full test suite verification (86/86 tests passing, 0 failures) and complete documentation synchronization.

## [2026-11-04] - Plan 8: Operational Dashboards & Analytics Completed
- **Plan 8 Task 1 & 2 (`commit c5c65c5`)**: Implemented analytics schemas (`app/schemas/analytics.py`) and analytics query service (`app/services/analytics.py`) covering AP queue pipeline metrics, touchless processing rate, 5-tier financial aging summary, MSME Section 43B(h) countdowns, ITC at risk, and TDS quarterly withholding. Verified in `tests/test_analytics_service.py`.
- **Plan 8 Task 3 (`commit 198b725`)**: Exposed REST endpoints (`GET /analytics/overview`, `GET /analytics/aging`, `GET /analytics/compliance`) with tenant RLS isolation and registered router in `app/main.py`. Verified in `tests/test_analytics_api.py`.
- **Plan 8 Task 4**: Full test suite verification (77/77 tests passing, 0 failures) and complete documentation synchronization.

## [2026-11-04] - Plan 7: ERP Integration Bridge Completed
- **Plan 7 Task 1 (`commit 7eb183b`)**: Implemented `ErpConfig` and `ErpPosting` models with Alembic migration `0009_erp_bridge.py` enforcing Postgres RLS. Verified in `tests/test_erp_models.py`.
- **Plan 7 Task 2 (`commit 6800d76`)**: Added balanced double-entry accounting journal generator (`generate_journal_voucher`) and pluggable ERP adapters (`GenericJsonAdapter`, `GenericCsvAdapter`, `TallyPrimeAdapter`, `SapBusinessOneAdapter`). Verified in `tests/test_erp_adapters.py`.
- **Plan 7 Task 3 (`commit 254167a`)**: Developed `post_invoice_to_erp` coordinator (`app/services/erp/service.py`) enforcing approval status gating, journal execution, invoice status transition (`approved` $\to$ `posted`), and immutable audit logging (`invoice.posted_to_erp`). Verified in `tests/test_erp_service.py`.
- **Plan 7 Task 4 (`commit ce4c58f`)**: Built REST APIs (`POST/GET /erp/configs`, `GET /invoices/{id}/journal-preview`, `POST /invoices/{id}/post-to-erp`, `GET /invoices/{id}/erp-posting`). Verified in `tests/test_erp_api.py`.
- **Plan 7 Task 5**: Full test suite verification (70/70 tests passing) and documentation synchronization.

## [2026-11-04] - Plan 6: Approval Workflows & Exception Resolution Completed
- **Plan 6 Task 1 (`commit 6581215`)**: Implemented `ApprovalPolicy`, `ApprovalRule`, `ApprovalRequest`, and `ApprovalStep` models with Alembic migration `0008_approval_workflows.py` enforcing Postgres RLS. Verified in `tests/test_workflow_models.py`.
- **Plan 6 Task 2 (`commit 13b130f`)**: Created cryptographic one-click action token generator and verifier (`app/services/workflow/tokens.py`) for email-based approvals. Verified in `tests/test_workflow_tokens.py`.
- **Plan 6 Task 3 (`commit 608f5ce`)**: Built approval workflow engine (`app/services/workflow/engine.py`) handling policy matching, step generation, multi-tier execution, rejection termination, and immutable audit logging (`invoice.approved`, `invoice.rejected`, `workflow.step_completed`). Verified in `tests/test_workflow_engine.py`.
- **Plan 6 Task 4 (`commit 27bd08c`)**: Built approval REST APIs (`POST/GET /approval-policies`, `POST /invoices/{id}/submit-for-approval`, `POST /approval-steps/{id}/action`, `POST /approval-tokens/{token}/execute`, `GET /invoices/{id}/approval-status`). Verified in `tests/test_workflow_api.py`.
- **Plan 6 Task 5**: Full test suite verification (61/61 tests passing) and documentation synchronization.

## [2026-11-04] - Plan 5: 2-Way & 3-Way Matching Engine Completed
- **Plan 5 Task 1 (`commit e327f1e`)**: Implemented `PurchaseOrder`, `PurchaseOrderLine`, `GoodsReceipt`, `GoodsReceiptLine`, `MatchRecord`, and `MatchingToleranceConfig` models with Alembic migration `0007_matching_engine.py` enforcing Postgres RLS. Verified in `tests/test_matching_models.py`.
- **Plan 5 Task 2 (`commit a2c870b`)**: Built 2-way and 3-way line matching engine (`app/services/matching/engine.py`) with hierarchical item/HSN matching, percentage & absolute amount tolerances, and variance classification (`PRICE_VARIANCE`, `QUANTITY_VARIANCE`, `TAX_VARIANCE`, `UNRECEIVED_GOODS`). Verified in `tests/test_matching_engine.py`.
- **Plan 5 Task 3 (`commit ec5c582`)**: Created `run_matching_pipeline` coordinator (`app/services/matching/runner.py`) handling PO resolution, GRN linking, Non-PO routing, invoice status transition (`matched` vs `matching_failed`), and immutable audit logging (`invoice.matched`). Verified in `tests/test_matching_runner.py`.
- **Plan 5 Task 4 (`commit 3123533`)**: Built REST APIs (`POST/GET /purchase-orders`, `POST/GET /goods-receipts`, `POST /invoices/{id}/match`, `GET /invoices/{id}/match-result`, `POST /matching/tolerances`). Verified in `tests/test_matching_api.py`.
- **Plan 5 Task 5**: Full test suite verification (54/54 tests passing) and documentation synchronization.

## [2026-11-04] - Plan 4: India Compliance Gate Completed
- **Plan 4 Task 1 (`commit b709824`)**: Implemented `ComplianceResult`, `TdsRateTable`, and `ValidationRuleConfig` models with Alembic migration `0006_compliance_gate.py` enforcing Postgres RLS. Verified in `tests/test_compliance_models.py`.
- **Plan 4 Task 2 (`commit 67ed45a`)**: Added GSTN validation clients, Luhn modulo 36 check digit calculator, Place of Supply (POS) tax component router (intra-state vs inter-state), and IRP e-invoice verification client. Verified in `tests/test_gstn_irp.py`.
- **Plan 4 Task 3 (`commit ff729e7`)**: Created MSME Section 43B(h) due date and countdown guard (15-day / 45-day statutory deadlines) and statutory TDS calculation engine (Sec 194C, 194J, 194I, 194Q, and Sec 393 ready) with Section 206AA missing-PAN 20% penalty. Verified in `tests/test_tds_msme.py`.
- **Plan 4 Task 4 (`commit 3fbabff`)**: Implemented `run_compliance_gate` rule runner evaluating enabled rules, auto-transitioning invoice status to `compliance_passed` or `compliance_failed`, and writing immutable audit events. Verified in `tests/test_compliance_runner.py`.
- **Plan 4 Task 5 (`commit 0c34e40`)**: Built compliance REST APIs (`POST /invoices/{id}/check-compliance`, `GET /invoices/{id}/compliance-results`, `POST /compliance/rules`, `GET /compliance/rules`). Verified in `tests/test_compliance_api.py`.
- **Plan 4 Task 6**: Full test suite verification (45/45 tests passing) and documentation synchronization.

## [2026-11-04] - Plan 3: AI Extraction & Confidence Scoring Completed
- **Plan 3 Task 1 (`commit 1117256`)**: Implemented `FieldConfidence[T]`, `ExtractedHeader`, `ExtractedLineItem`, and `ExtractionResult` with automated `is_low_confidence()` threshold gating. Verified in `tests/test_extraction_schemas.py`.
- **Plan 3 Task 2 (`commit 2c14ffc`)**: Created provider-agnostic `BaseLLMClient` protocol, `MockLLMClient`, `GeminiLLMClient`, `OpenAILLMClient`, and dynamic client factory with configuration in `app/config.py`. Verified in `tests/test_llm_adapter.py`.
- **Plan 3 Task 3 (`commit 85af100`)**: Added `VendorTemplate` model and Alembic migration `0005_vendor_templates.py` with Postgres RLS for tracking learned layouts and confirmation counts. Verified in `tests/test_template_models.py`.
- **Plan 3 Task 4 (`commit a043044`)**: Developed extraction pipeline coordinator (`app/services/extraction.py`) performing document fetching, LLM execution, vendor auto-linking, invoice line population, status routing, and audit event recording. Verified in `tests/test_extraction_pipeline.py`.
- **Plan 3 Task 5 (`commit 0c0f6e0`)**: Built extraction API routes (`POST /invoices/{id}/extract`, `GET /invoices/{id}/extracted-data`, `POST /invoices/{id}/confirm`) with human override editing and template learning flywheel. Verified in `tests/test_extraction_api.py`.
- **Plan 3 Task 6**: Full test suite verification (27/27 tests passing) and documentation synchronization.

## [2026-11-03] - Plan 2: Invoice Capture & Storage Completed
- **Plan 2 Task 1 (`commit 433f757`)**: Implemented pluggable `StorageBackend` protocol and `LocalStorageBackend` supporting isolated uploads per tenant. Verified in `tests/test_storage.py`.
- **Plan 2 Task 2 (`commit 90a8318`)**: Built deterministic Indian IRP e-invoice JSON parser (`app/services/e_invoice.py`) extracting header, tax breakdown, IRN, and itemized lines with 100% confidence. Verified in `tests/test_einvoice.py`.
- **Plan 2 Task 3 (`commit 729d0f9`)**: Added `Invoice`, `InvoiceLine`, and `Document` models with Alembic migration `0004_invoices_documents.py` enforcing Postgres RLS. Verified in `tests/test_invoice_models.py`.
- **Plan 2 Task 4 (`commit e57d4f5`)**: Created `app/services/duplicate.py` providing SHA-256 binary hash duplicate checks and active metadata checks. Verified in `tests/test_duplicate.py`.
- **Plan 2 Task 5 (`commit b9d7171`)**: Built invoice intake API (`POST /invoices/upload`, `POST /invoices/json`, `GET /invoices`, `GET /invoices/{id}`, `GET /invoices/{id}/document`) with auto-vendor creation for e-invoices, audit recording, and duplicate blocking (409 Conflict). Verified in `tests/test_invoices.py`.
- **Plan 2 Task 6 (`commit 617f8b2`)**: Full test suite verification (20/20 tests passing) and documentation synchronization.

## [2026-11-03] - Plan 1: Foundation Implementation Completed
- **Task 1 (`commit e117c75`)**: Scaffolded project layout, `pyproject.toml`, `docker-compose.yml`, `.env.example`, `.gitignore`, `app/main.py` with `/health` endpoint, and `tests/test_health.py`.
- **Task 2 (`commit 8b46de1`)**: Implemented `app/config.py` using `pydantic-settings` with environment overrides and wrote unit tests in `tests/test_config.py`.
- **Task 3 (`commit d8ce315`)**: Configured async database engine, session factory, `set_tenant` helper, and async Alembic integration (`alembic.ini`, `alembic/env.py`, `tests/conftest.py`, `tests/test_db.py`).
- **Task 4 (`commit 7a672c4`)**: Built `Base`, `TenantMixin`, `Tenant`, and `User` models. Created Alembic migration `0001_tenancy_rls.py` enabling and forcing Postgres Row-Level Security. Verified cross-tenant isolation in `tests/test_tenancy.py`.
- **Task 5 (`commit 827a297`)**: Implemented bcrypt password hashing, PyJWT token generation and verification, `AuthContext` dependency, tenant bootstrap endpoint (`/tenants/bootstrap`), and login endpoint (`/auth/login`). Verified in `tests/test_auth.py`.
- **Task 6 (`commit c9454df`)**: Created `Vendor` model and Alembic migration `0002_vendors.py` with RLS. Implemented tenant-scoped vendor CRUD routes (`POST`, `GET`, `PATCH /vendors`) and verified in `tests/test_vendors.py`.
- **Task 7 (`commit ba6e196`)**: Created `AuditEvent` model, service `record_audit`, and Alembic migration `0003_audit_events.py` with DB-level immutability trigger (`audit_events_no_update_delete`). Added admin-only `GET /audit-events` and wired vendor audit logging. Verified in `tests/test_audit.py`.
- **Task 8 (`commit 64f32c1`)**: Authored developer onboarding `README.md`, updated `PROGRESS.md`, and validated entire 11-test suite from cold start (`11 passed, 100%`).

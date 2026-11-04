# Implementation Plan 9: Nightly Reconciliation & Operational Workers

**Date:** 2026-11-04  
**Scope:** Automated GSTR-2B ITC reconciliation engine, Indian statutory MSME Section 43B(h) breach escalation monitor, and automated background reconciliation jobs.

---

## 1. System Vision & Business Requirements

### A. GSTR-2B Input Tax Credit (ITC) Auto-Reconciliation
Under Indian GST Law (Section 16(2)(aa) of the CGST Act), a buyer is strictly permitted to claim Input Tax Credit (ITC) only if the invoice has been uploaded by the supplier and reflected in the buyer's auto-drafted **GSTR-2B** statement.
- **Problem:** Accounts Payable teams pay suppliers, but if the supplier defaults on filing GSTR-1, the buyer faces GST department notices, 18% interest, and disallowance of ITC.
- **Solution:**
  1. Ingest GSTR-2B statements (via JSON or API).
  2. Reconcile against SmartAP internal purchase invoices on 4 primary keys:
     - Supplier GSTIN
     - Document / Invoice Number (with clean normalization for punctuation/prefixes)
     - Invoice Date
     - Taxable Value & Tax Amounts (CGST, SGST, IGST)
  3. Classify matches into clear audit buckets:
     - `EXACT_MATCH`: 100% agreement on numbers and tax values.
     - `AMOUNT_MISMATCH`: Invoice found in both books and GSTR-2B, but tax or taxable amounts differ.
     - `MISSING_IN_GSTR2B`: Invoiced in books, but supplier has not uploaded to GST portal (ITC at immediate risk; withhold payment or issue debit note).
     - `MISSING_IN_BOOKS`: Present in GSTR-2B on GST portal, but missing in internal AP ledger (unrecorded liability / misplaced bill).

### B. MSME Section 43B(h) Statutory Escalation Scanner
Section 43B(h) of the Income Tax Act strictly disallows deduction of expenses payable to Micro and Small enterprises if unpaid beyond 15 days (unwritten agreement) or 45 days (written agreement).
- Automatically scans all unpaid MSME invoices across the tenant.
- Generates high-priority warnings when countdown $\le 7$ days.
- Flags breaches when countdown $< 0$ days with calculated income tax exposure.

---

## 2. Architecture & Data Models

### A. Database Models (`app/models/reconciliation.py`)
1. **`Gstr2bEntry` (TenantMixin)**:
   - `supplier_gstin`: String(15), indexed
   - `supplier_name`: String(255)
   - `invoice_number`: String(100), indexed
   - `invoice_date`: Date
   - `invoice_type`: String(20) default "R" (Regular, Debit Note, Credit Note)
   - `total_amount`: Numeric(15, 2)
   - `taxable_amount`: Numeric(15, 2)
   - `cgst_amount`: Numeric(15, 2)
   - `sgst_amount`: Numeric(15, 2)
   - `igst_amount`: Numeric(15, 2)
   - `itc_available`: Boolean default True
   - `filing_period`: String(10) (e.g. "11-2026")
   - `raw_data`: JSONB
2. **`ReconciliationRecord` (TenantMixin)**:
   - `invoice_id`: UUID ForeignKey("invoices.id"), nullable, indexed
   - `gstr2b_entry_id`: UUID ForeignKey("gstr2b_entries.id"), nullable, indexed
   - `match_status`: String(30), indexed (`EXACT_MATCH`, `AMOUNT_MISMATCH`, `MISSING_IN_GSTR2B`, `MISSING_IN_BOOKS`)
   - `tax_difference`: Numeric(15, 2) default 0.00
   - `itc_eligible`: Boolean default True
   - `reconciled_at`: DateTime
   - `details`: JSONB
3. **Alembic Migration**: `0010_reconciliation.py` with Postgres RLS enabled.

---

## 3. Implementation Tasks (TDD)

- **Task 1: Data Models & Migration (`app/models/reconciliation.py`, `alembic/versions/0010_reconciliation.py`)**:
  - Implement `Gstr2bEntry` and `ReconciliationRecord` with `TenantMixin`.
  - Migration enforcing Postgres RLS.
  - Unit test in `tests/test_reconciliation_models.py`.

- **Task 2: GSTR-2B Parser & Reconciliation Engine (`app/services/reconciliation/engine.py`)**:
  - GSTR-2B JSON parser extracting B2B invoices and credit/debit notes.
  - Fuzzy invoice number normalizer (`INV/2026/001` $\leftrightarrow$ `INV2026001`).
  - Matching algorithm classifying into `EXACT_MATCH`, `AMOUNT_MISMATCH`, `MISSING_IN_GSTR2B`, `MISSING_IN_BOOKS`.
  - Unit tests in `tests/test_reconciliation_engine.py`.

- **Task 3: MSME Escalation & Background Worker Tasks (`app/services/reconciliation/worker.py`)**:
  - Daily MSME countdown escalation scan.
  - Audit logging of reconciliation and escalation events.
  - Unit tests in `tests/test_reconciliation_worker.py`.

- **Task 4: Reconciliation REST API Endpoints (`app/api/routes/reconciliation.py`)**:
  - `POST /reconciliation/gstr2b/upload`: Ingest GSTR-2B data.
  - `POST /reconciliation/run`: Execute automated reconciliation against books.
  - `GET /reconciliation/summary`: Fetch ITC reconciliation summary and breakdown.
  - `POST /reconciliation/msme-escalate`: Run MSME statutory alert scan.
  - Include router in `app/main.py`.
  - Integration tests in `tests/test_reconciliation_api.py`.

- **Task 5: Full Suite Verification & Operating Documentation**:
  - Run full test suite (`uv run pytest -v`).
  - Synchronize `PROGRESS.md`, `walkthrough.md`, `learning.md`, `log_changes.md`, `chat_history.md`.

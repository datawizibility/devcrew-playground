# Implementation Plan 4: India Compliance Gate

**Date:** 2026-11-04  
**Scope:** Native statutory validation rules engine for Indian Accounts Payable (GSTN, IRP, MSME Sec 43B(h), statutory TDS engine including ITA 2025 Sec 393 ready).

---

## 1. Objectives & Compliance Rules
SmartAP's primary defensive moat is embedding non-negotiable statutory rules directly into the invoice processing pipeline before 2-way/3-way matching and ERP posting:

1. **GSTN Live Status Verification:**
   - Vendor GSTIN status check: Active vs Suspended vs Cancelled vs Composition scheme.
   - Cross-check invoice Place of Supply (POS) and GSTIN state codes against vendor master.
   - Multi-tax component breakdown validation (CGST + SGST vs IGST based on intra-state vs inter-state rules).

2. **IRP e-Invoice Verification (B2B Mandate):**
   - For vendors with aggregate turnover > ₹5 Cr threshold (or flagged as e-invoicing mandatory), verify IRN generation, digital signature validity, and signed QR code authenticity.

3. **MSME Section 43B(h) Deduction Protection:**
   - Identify vendors registered under Udyam (Micro & Small enterprises).
   - Enforce statutory payment deadlines: 15 days (no written agreement) or maximum 45 days (with written agreement).
   - Generate compliance alerts and breach countdowns. Invoices breaching deadline are flagged to prevent year-end tax deduction disallowance under Sec 43B(h).

4. **Statutory TDS Engine (Income Tax Act 1961 & ITA 2025 Sec 393):**
   - Rate table with statutory sections: 194C (Contractor: 1% ind/HUF, 2% co), 194J (Professional fees: 10%, Technical: 2%), 194I (Rent: land/building 10%, plant/machinery 2%), 194Q (Purchase of goods: 0.1%), and future-proof Section 393 consolidation.
   - Lower/Nil deduction certificates (Sec 197) support.
   - Calculate withholding tax amount automatically and flag discrepancies with invoice details.

5. **Configurable Compliance Gate Runner & Status Transition:**
   - Execute tenant-enabled rules against extracted invoice data.
   - Any `BLOCK` violation sets `invoice.status = "compliance_failed"`.
   - Clean pass sets `invoice.status = "compliance_passed"`.
   - Immutable audit logging for every evaluation.

---

## 2. Architecture & Database Design

### New Tables
1. `compliance_results`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `invoice_id`: UUID (FK invoices.id)
   - `check_code`: VARCHAR(50) (e.g., `GSTIN_STATUS`, `GST_TAX_RATE`, `IRN_VALIDITY`, `MSME_43BH`, `TDS_APPLICABILITY`)
   - `status`: VARCHAR(20) (`PASS`, `FAIL`, `WARN`, `SKIPPED`)
   - `severity`: VARCHAR(20) (`BLOCK`, `WARN`, `INFO`)
   - `message`: TEXT
   - `evidence`: JSONB (raw details, dates, calculations)
   - `created_at`: TIMESTAMPTZ

2. `tds_rates`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `section_code`: VARCHAR(20) (e.g. `194C`, `194J_TECH`, `194J_PROF`, `194I_BUILDING`, `194Q`, `SEC_393`)
   - `nature_of_payment`: VARCHAR(100)
   - `rate_individual`: NUMERIC(5, 2)
   - `rate_company`: NUMERIC(5, 2)
   - `threshold_amount`: NUMERIC(14, 2)
   - `effective_from`: DATE
   - `effective_to`: DATE (optional)

3. `validation_rule_configs`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `rule_code`: VARCHAR(50)
   - `rule_name`: VARCHAR(100)
   - `is_enabled`: BOOLEAN (default True)
   - `severity`: VARCHAR(20) (`BLOCK`, `WARN`)
   - `parameters`: JSONB (e.g., max_payment_days, turnover_threshold)
   - `created_at`: TIMESTAMPTZ

### Row-Level Security
All 3 tables implement Postgres RLS with `FORCE ROW LEVEL SECURITY` and `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid`.

---

## 3. Implementation Tasks

- **Task 1:** Models & Alembic Migration `0006_compliance_gate.py`
- **Task 2:** External Service Integration Adapters (GSTN & IRP) with offline mock adapters.
- **Task 3:** MSME 43B(h) and TDS Statutory Calculation Engines.
- **Task 4:** Compliance Gate Pipeline Runner (`run_compliance_gate`).
- **Task 5:** REST APIs (`/invoices/{id}/check-compliance`, `/invoices/{id}/compliance-results`, `/compliance/rules`).
- **Task 6:** Comprehensive Test Suite & Documentation.

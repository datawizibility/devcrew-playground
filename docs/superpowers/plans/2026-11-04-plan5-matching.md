# Implementation Plan 5: 2-Way & 3-Way Matching Engine

**Date:** 2026-11-04  
**Scope:** Automated line-item matching (Invoice ↔ PO and Invoice ↔ PO ↔ GRN), tolerance rules, variance categorization, non-PO routing, and match exception resolution.

---

## 1. Objectives & Business Logic

1. **Purchase Order & Goods Receipt Ingestion:**
   - Ingest and store POs with itemized lines (`PurchaseOrder`, `PurchaseOrderLine`).
   - Ingest and store Goods Receipt Notes / Receipts (`GoodsReceipt`, `GoodsReceiptLine`) linked to POs.
   - Track received vs accepted vs rejected quantities.

2. **Line-Level 2-Way Matching (Invoice ↔ PO):**
   - Match invoice lines against PO lines by item code, HSN code, or description.
   - Price check: Compare Invoice Unit Price against PO Unit Price.
   - Quantity check: Compare Invoice Quantity against PO Quantity.
   - Calculate price variance, quantity variance, and tax amount variance.

3. **Line-Level 3-Way Matching (Invoice ↔ PO ↔ GRN):**
   - Compare Invoice Quantity against GRN Accepted Quantity (`quantity_accepted`).
   - Flag discrepancies where invoiced quantity exceeds accepted quantity, or goods have not yet been received.
   - Compare Invoice Price against PO Price.

4. **Tolerance Management & Variance Categorization:**
   - Configurable tolerances per tenant and per vendor (`MatchingToleranceConfig`):
     - `price_tolerance_pct` (e.g. 2.00%)
     - `quantity_tolerance_pct` (e.g. 0.00% or 1.00%)
     - `amount_tolerance_abs` (e.g. ₹50.00 for currency rounding)
   - Variance categorization: `PRICE_VARIANCE`, `QUANTITY_VARIANCE`, `TAX_VARIANCE`, `UNRECEIVED_GOODS`, `UNMATCHED_LINE`.

5. **Invoice Status Routing & Audit Trail:**
   - Within tolerance: `invoice.status = "matched"`.
   - Outside tolerance / discrepancies: `invoice.status = "matching_failed"`.
   - Immutable audit event recorded via `record_audit` (`invoice.matched`).

---

## 2. Architecture & Database Design

### New Tables
1. `purchase_orders`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `vendor_id`: UUID (FK vendors.id)
   - `po_number`: VARCHAR(100) (index)
   - `po_date`: DATE
   - `status`: VARCHAR(30) (`OPEN`, `CLOSED`, `PARTIALLY_RECEIVED`)
   - `currency`: VARCHAR(3) (default 'INR')
   - `total_amount`: NUMERIC(15, 2)
   - `created_at`, `updated_at`: TIMESTAMPTZ

2. `purchase_order_lines`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `po_id`: UUID (FK purchase_orders.id CASCADE)
   - `line_number`: INTEGER
   - `item_code`: VARCHAR(100) (nullable, index)
   - `item_description`: VARCHAR(500)
   - `hsn_code`: VARCHAR(20) (nullable)
   - `quantity`: NUMERIC(12, 4)
   - `unit_price`: NUMERIC(15, 4)
   - `taxable_amount`: NUMERIC(15, 2)
   - `tax_rate`: NUMERIC(5, 2)
   - `total_amount`: NUMERIC(15, 2)

3. `goods_receipts`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `po_id`: UUID (FK purchase_orders.id)
   - `vendor_id`: UUID (FK vendors.id)
   - `grn_number`: VARCHAR(100) (index)
   - `receipt_date`: DATE
   - `status`: VARCHAR(30) (`RECEIVED`, `ACCEPTED`, `PARTIAL_REJECT`)
   - `created_at`, `updated_at`: TIMESTAMPTZ

4. `goods_receipt_lines`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `grn_id`: UUID (FK goods_receipts.id CASCADE)
   - `po_line_id`: UUID (FK purchase_order_lines.id, nullable)
   - `line_number`: INTEGER
   - `item_code`: VARCHAR(100) (nullable)
   - `item_description`: VARCHAR(500)
   - `quantity_received`: NUMERIC(12, 4)
   - `quantity_accepted`: NUMERIC(12, 4)
   - `quantity_rejected`: NUMERIC(12, 4)

5. `match_records`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `invoice_id`: UUID (FK invoices.id CASCADE)
   - `po_id`: UUID (FK purchase_orders.id, nullable)
   - `grn_id`: UUID (FK goods_receipts.id, nullable)
   - `match_type`: VARCHAR(20) (`2_WAY`, `3_WAY`, `NON_PO`)
   - `status`: VARCHAR(20) (`MATCHED`, `VARIANCE`, `UNMATCHED`)
   - `price_variance`: NUMERIC(15, 2)
   - `quantity_variance`: NUMERIC(12, 4)
   - `tax_variance`: NUMERIC(15, 2)
   - `total_variance`: NUMERIC(15, 2)
   - `details`: JSONB
   - `created_at`: TIMESTAMPTZ

6. `matching_tolerances`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `vendor_id`: UUID (FK vendors.id, nullable)
   - `price_tolerance_pct`: NUMERIC(5, 2) (default 2.00)
   - `quantity_tolerance_pct`: NUMERIC(5, 2) (default 0.00)
   - `amount_tolerance_abs`: NUMERIC(15, 2) (default 50.00)
   - `created_at`, `updated_at`: TIMESTAMPTZ

### Row-Level Security
All 6 tables enforce PostgreSQL Row-Level Security with `FORCE ROW LEVEL SECURITY` and `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid`.

---

## 3. Implementation Tasks

- **Task 1:** Matching Data Models (`PurchaseOrder`, `PurchaseOrderLine`, `GoodsReceipt`, `GoodsReceiptLine`, `MatchRecord`, `MatchingToleranceConfig`) & Alembic Migration `0007_matching_engine.py` with Postgres RLS.
- **Task 2:** Line Matching Engine & Tolerance Verification (`app/services/matching/engine.py`):
  - 2-way comparison (Invoice Line ↔ PO Line).
  - 3-way comparison (Invoice Line ↔ PO Line ↔ GRN Line).
  - Variance categorization and tolerance evaluation.
- **Task 3:** Matching Pipeline Runner (`app/services/matching/runner.py`) with invoice status transition (`matched` vs `matching_failed`) and audit event recording.
- **Task 4:** REST APIs for PO/GRN ingestion and Matching operations (`app/api/routes/matching.py`).
- **Task 5:** Full Suite Verification & Operating Documentation (`PROGRESS.md`, `walkthrough.md`, `learning.md`, `log_changes.md`, `chat_history.md`).

# Implementation Plan 8: Operational Dashboards & Analytics

**Date:** 2026-11-04  
**Scope:** Real-time analytics, AP Queue pipeline metrics, Invoice Aging analysis, Touchless rate calculation, and Indian Statutory Dashboards (MSME 43B(h) countdowns, ITC-at-risk, TDS quarterly withholding).

---

## 1. Objectives & Metrics

1. **AP Queue Pipeline Overview:**
   - Real-time count and total monetary liability of invoices segmented across lifecycle stages:
     - `intake`
     - `needs_review`
     - `extracted`
     - `compliance_failed`
     - `compliance_passed`
     - `matching_failed`
     - `matched`
     - `pending_approval`
     - `approved`
     - `posted`
     - `rejected`
   - Total invoices count and total payable value.

2. **AP Aging Analysis:**
   - Standard 5-tier financial aging buckets based on invoice date:
     - `0_15_days`: 0–15 days old
     - `16_30_days`: 16–30 days old
     - `31_45_days`: 31–45 days old
     - `46_60_days`: 46–60 days old
     - `over_60_days`: > 60 days old
   - Itemized invoice count and sum total liability per bucket.

3. **Touchless Processing Rate:**
   - Calculates the percentage of total invoices that flowed from capture through extraction without manual human field review (`is_e_invoice=True` or automated trusted template processing).

4. **Indian Statutory Compliance Analytics:**
   - **MSME 43B(h) Countdown Monitor:**
     - Tracks pending invoices from Micro & Small suppliers.
     - Segregates into:
       - `breached` (days remaining < 0, disallowance risk active)
       - `warning` (0–7 days remaining before deadline)
       - `safe` (> 7 days remaining)
     - Total liability at risk of tax deduction disallowance under Section 43B(h).
   - **Input Tax Credit (ITC) at Risk:**
     - Total GST Input Tax Credit (CGST + SGST + IGST) associated with invoices failing compliance (e.g., cancelled/suspended vendor GSTINs).
   - **TDS Quarterly Summary:**
     - Aggregated withholding amounts grouped by statutory section (`194C`, `194J`, `194I`, `194Q`, `SEC_393`).

---

## 2. Architecture & Design

- Aggregation calculations executed in SQL using SQLAlchemy async session with RLS tenant isolation (`SELECT ... WHERE tenant_id = current_tenant`).
- Service layer `app/services/analytics.py` providing deterministic analytic queries.
- REST endpoints in `app/api/routes/analytics.py`:
  - `GET /analytics/overview`: Queue summary, total payable, and touchless processing rate.
  - `GET /analytics/aging`: 5-tier AP aging breakdown.
  - `GET /analytics/compliance`: MSME countdowns, ITC-at-risk, and TDS quarterly summary.

---

## 3. Implementation Tasks

- **Task 1:** Analytics Schemas (`app/schemas/analytics.py`).
- **Task 2:** Analytics Query Service (`app/services/analytics.py`) with unit tests.
- **Task 3:** Analytics REST API Endpoints (`app/api/routes/analytics.py`) with integration tests.
- **Task 4:** Full Suite Verification & Operating Documentation (`PROGRESS.md`, `walkthrough.md`, `learning.md`, `log_changes.md`, `chat_history.md`).

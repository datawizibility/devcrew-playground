# Implementation Plan 6: Approval Workflows & Exception Resolution

**Date:** 2026-11-04  
**Scope:** Configurable multi-tier approval policies, approval steps, one-click tokenized approvals, exception resolution, and invoice status transitions (`pending_approval`, `approved`, `rejected`).

---

## 1. Objectives & Business Logic

1. **Configurable Approval Policies (`ApprovalPolicy` & `ApprovalRule`):**
   - Threshold-based tiering (e.g. ₹0–₹50,000 $\to$ Level 1 AP Lead; ₹50,000–₹5,00,000 $\to$ Level 2 Department Head; > ₹5,00,000 $\to$ Level 3 CFO).
   - Rules based on: amount thresholds, vendor ID, exception flags (`has_compliance_warning`, `has_price_variance`), non-PO vs PO.
   - Sequential multi-level approval steps.

2. **Approval Instances & Step Tracking (`ApprovalRequest` & `ApprovalStep`):**
   - When an invoice is submitted for approval:
     - Match applicable policy based on invoice amount & vendor.
     - Generate sequential approval steps assigned to specific roles or users.
     - Set `invoice.status = "pending_approval"`.
     - Generate secure signed action tokens for one-click email/remote approvals.

3. **Approval Execution & Secure Tokenized Actions:**
   - Actions: `APPROVE`, `REJECT`, `REQUEST_CORRECTION`.
   - Tokenized one-click approval endpoint (`POST /approvals/actions/token-execute?token=...`) allowing approvers to sign off via secure cryptographic token without requiring a login session.
   - Standard authenticated approval endpoint (`POST /approvals/steps/{step_id}/action`).
   - If a step is approved:
     - If more steps remain: advance to next step.
     - If all steps approved: set `invoice.status = "approved"`.
   - If any step is rejected:
     - Terminate workflow; set `invoice.status = "rejected"`.

4. **Exception Handling & Comments:**
   - Track approval comments, rejection reasons, and variance override notes.
   - Immutable audit logging for every workflow creation, step transition, and final decision.

---

## 2. Architecture & Database Design

### New Tables
1. `approval_policies`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `name`: VARCHAR(100)
   - `description`: TEXT
   - `min_amount`: NUMERIC(15, 2) (default 0.00)
   - `max_amount`: NUMERIC(15, 2) (nullable, open-ended if null)
   - `is_active`: BOOLEAN (default True)
   - `priority`: INTEGER (default 1)
   - `created_at`, `updated_at`: TIMESTAMPTZ

2. `approval_rules`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `policy_id`: UUID (FK approval_policies.id CASCADE)
   - `step_number`: INTEGER
   - `approver_role`: VARCHAR(30) (e.g. `ap_team`, `approver`, `admin`)
   - `approver_user_id`: UUID (nullable, FK users.id)
   - `name`: VARCHAR(100)

3. `approval_requests`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `invoice_id`: UUID (FK invoices.id CASCADE)
   - `policy_id`: UUID (FK approval_policies.id)
   - `status`: VARCHAR(30) (`PENDING`, `APPROVED`, `REJECTED`, `CANCELLED`)
   - `current_step_number`: INTEGER (default 1)
   - `created_at`, `updated_at`: TIMESTAMPTZ

4. `approval_steps`
   - `id`: UUID (PK)
   - `tenant_id`: UUID (FK tenants.id)
   - `request_id`: UUID (FK approval_requests.id CASCADE)
   - `step_number`: INTEGER
   - `approver_role`: VARCHAR(30)
   - `approver_user_id`: UUID (nullable, FK users.id)
   - `status`: VARCHAR(30) (`PENDING`, `APPROVED`, `REJECTED`, `SKIPPED`)
   - `decision_by_user_id`: UUID (nullable, FK users.id)
   - `decision_notes`: TEXT (nullable)
   - `decided_at`: TIMESTAMPTZ (nullable)
   - `action_token`: VARCHAR(255) (unique, signed token for one-click action)
   - `created_at`, `updated_at`: TIMESTAMPTZ

### Row-Level Security
All 4 tables enforce PostgreSQL Row-Level Security with `FORCE ROW LEVEL SECURITY` and `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid`.

---

## 3. Implementation Tasks

- **Task 1:** Approval Workflow Models & Alembic Migration `0008_approval_workflows.py` with Postgres RLS.
- **Task 2:** Tokenized Action Generator & Verification Service (`app/services/workflow/tokens.py`).
- **Task 3:** Workflow Policy Evaluator & Engine (`app/services/workflow/engine.py`):
  - Policy selection based on invoice amount.
  - Request and step generation.
  - Step approval / rejection execution with invoice status transition.
- **Task 4:** REST APIs for Approval Workflows (`app/api/routes/approvals.py`):
  - Policy & Rule management (`POST/GET /approval-policies`).
  - Invoice submission (`POST /invoices/{id}/submit-for-approval`).
  - Step decision (`POST /approval-steps/{id}/action`).
  - One-click tokenized execution (`POST /approval-tokens/{token}/execute`).
  - Request details query (`GET /invoices/{id}/approval-status`).
- **Task 5:** Suite Verification & Operating Documentation (`PROGRESS.md`, `walkthrough.md`, `learning.md`, `log_changes.md`, `chat_history.md`).

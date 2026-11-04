# SmartAP India — Complete User & Operations Manual

Welcome to **SmartAP India**, the enterprise Accounts Payable (AP) automation and statutory compliance platform designed specifically for Indian mid-market enterprises.

This manual explains what SmartAP India is, how its lifecycle works, and provides step-by-step instructions on how to use every feature via the interactive **Swagger UI** or REST API.

---

## Table of Contents
1. [System Overview & Key Concepts](#1-system-overview--key-concepts)
2. [Quick Start & Accessing the Platform](#2-quick-start--accessing-the-platform)
3. [User Roles & Security Permissions](#3-user-roles--security-permissions)
4. [End-to-End AP Lifecycle (Step-by-Step Tutorial)](#4-end-to-end-ap-lifecycle-step-by-step-tutorial)
   - [Step 1: Bootstrap Tenant & Authenticate](#step-1-bootstrap-tenant--authenticate)
   - [Step 2: Onboard Vendors with Statutory Fields](#step-2-onboard-vendors-with-statutory-fields)
   - [Step 3: Capture Invoices (PDF/Image or E-Invoice)](#step-3-capture-invoices-pdfimage-or-e-invoice)
   - [Step 4: AI Extraction & Review](#step-4-ai-extraction--review)
   - [Step 5: Execute India Statutory Compliance Gate](#step-5-execute-india-statutory-compliance-gate)
   - [Step 6: Run 2-Way & 3-Way Matching Engine](#step-6-run-2-way--3-way-matching-engine)
   - [Step 7: Multi-Tier Approval & One-Click Sign-Off](#step-7-multi-tier-approval--one-click-sign-off)
   - [Step 8: Post Balanced Journal Voucher to ERP](#step-8-post-balanced-journal-voucher-to-erp)
5. [Nightly Reconciliation & Analytics](#5-nightly-reconciliation--analytics)
   - [GSTR-2B Auto-Reconciliation & ITC Defense](#gstr-2b-auto-reconciliation--itc-defense)
   - [MSME Section 43B(h) Countdown Scanner](#msme-section-43bh-countdown-scanner)
   - [Real-Time Financial Aging & AP Queue Dashboards](#real-time-financial-aging--ap-queue-dashboards)
6. [Immutable Audit Trail](#6-immutable-audit-trail)
7. [Troubleshooting & Common Questions](#7-troubleshooting--common-questions)

---

## 1. System Overview & Key Concepts

Unlike standard global AP software (which lacks Indian tax rules) or legacy domestic tools (which have complex, slow interfaces), SmartAP India embeds **native Indian statutory compliance directly into the invoice processing pipeline**.

```
┌─────────────────┐      ┌────────────────────┐      ┌───────────────────────────┐
│ 1. INTAKE       │ ───► │ 2. AI EXTRACTION   │ ───► │ 3. INDIA COMPLIANCE GATE  │
│ Multi-channel   │      │ Multimodal LLM     │      │ GSTN, Place of Supply     │
│ E-Invoice JSON  │      │ Template Learning  │      │ MSME 43B(h), Sec 194C TDS │
└─────────────────┘      └────────────────────┘      └───────────────────────────┘
                                                                   │
                                                                   ▼
┌─────────────────┐      ┌────────────────────┐      ┌───────────────────────────┐
│ 6. ERP POSTING  │ ◄─── │ 5. APPROVAL ENGINE │ ◄─── │ 4. 3-WAY MATCHING         │
│ Balanced JV     │      │ Multi-Tier Chains  │      │ Invoice ↔ PO ↔ GRN        │
│ Tally, SAP, CSV │      │ 1-Click Email Token│      │ Line Consumption Tracking │
└─────────────────┘      └────────────────────┘      └───────────────────────────┘
```

### The Core Moats:
- **Zero-OCR E-Invoicing**: Automatically detects and parses NIC/IRP-signed standard JSON e-invoices with 100% precision and verified QR/IRN codes.
- **Place of Supply (POS) Engine**: Automatically checks vendor GSTIN state vs buyer GSTIN state and verifies whether CGST+SGST (intra-state) or IGST (inter-state) was billed.
- **MSME Section 43B(h) Countdown**: Protects against tax disallowances by tracking statutory payment deadlines: exactly 15 days if unwritten, max 45 days if a written agreement exists.
- **Dynamic TDS Deduction**: Classifies entities via the 4th character of PAN and applies statutory rates under Sections 194C, 194J, 194I, 194Q with threshold exemptions.
- **Strict Row-Level Security (RLS)**: Enforces cryptographic multi-tenant data separation inside PostgreSQL.

---

## 2. Quick Start & Accessing the Platform

### A. Accessing Swagger UI (The Interactive Browser Tool)
When the application server is running, navigate to:
👉 **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**

This interface lists all API endpoints, models, parameters, and allows you to test any API directly in your browser by clicking **"Try it out"** $\to$ **"Execute"**.

### B. Accessing ReDoc Alternative Documentation
👉 **[http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)**

### C. Server Health Check
To verify that your server is active and connected to PostgreSQL:
```bash
curl http://127.0.0.1:8000/health
# Returns: {"status": "ok"}
```

---

## 3. User Roles & Security Permissions

SmartAP India enforces Role-Based Access Control (RBAC):
- **`admin`**: Full system access. Can configure approval policies, ERP connections, manage users, and view the immutable audit trail.
- **`ap_team`**: Operational AP accountants. Ingests invoices, triggers extraction, runs compliance gates, initiates matching, and posts vouchers to ERP.
- **`approver`**: Department heads, controllers, and CFOs. Approves or rejects assigned workflow steps.
- **`viewer`**: Read-only auditor. Can review invoices and reports but cannot alter invoice data or decide approvals.

---

## 4. End-to-End AP Lifecycle (Step-by-Step Tutorial)

Follow these steps in **Swagger UI** (`http://127.0.0.1:8000/docs`) to run an invoice from upload to ERP posting.

### Step 1: Bootstrap Tenant & Authenticate

1. Open Swagger UI, expand **`POST /tenants/bootstrap`**, click **"Try it out"**.
2. Enter the bootstrap payload:
   ```json
   {
     "company_name": "Acme Industries India Pvt Ltd",
     "admin_email": "admin@acme.test",
     "admin_password": "Password123!"
   }
   ```
3. Click **"Execute"**. The response returns:
   - `tenant_id`: Your company's unique tenant UUID.
   - `access_token`: A signed JWT bearer token.
4. **Authorize Swagger UI**:
   - Copy the `access_token`.
   - Scroll to the top right of the Swagger UI page and click the green **"Authorize"** button.
   - Paste the token into the `Value` field and click **"Authorize"**.
   - *All subsequent requests in Swagger UI will now be authenticated automatically!*

---

### Step 2: Onboard Vendors with Statutory Fields

Before processing bills, register your suppliers:
1. Expand **`POST /vendors`**, click **"Try it out"**.
2. Enter the vendor payload:
   ```json
   {
     "legal_name": "Bharat Precision Tools Ltd",
     "gstin": "27AAPCS1234A1Z5",
     "pan": "AAPCS1234A",
     "udyam_number": "UDYAM-MH-02-0012345",
     "email": "billing@bharattools.test",
     "phone": "+919876543210",
     "is_msme": true
   }
   ```
3. Click **"Execute"**. Copy the returned vendor `id`.

> [!NOTE]
> For standard IRP e-invoices, SmartAP India automatically creates and links the vendor if they do not exist yet!

---

### Step 3: Capture Invoices (PDF/Image or E-Invoice)

SmartAP India provides two intake endpoints:

#### Option A: Direct E-Invoice JSON Ingestion (Recommended for Zero OCR)
1. Expand **`POST /invoices/json`**, click **"Try it out"**.
2. Enter an IRP-compliant invoice payload (with `SellerDtls`, `BuyerDtls`, `ItemList`, and `ValDtls`).
3. Click **"Execute"**.
4. The system validates the IRN, extracts item lines, calculates taxes, and outputs `status: "extracted"`. Copy the `invoice_id`.

#### Option B: Upload Document (PDF / Scan / Image)
1. Expand **`POST /invoices/upload`**, click **"Try it out"**.
2. Choose your invoice file (PDF, PNG, JPG, TIFF up to 25MB).
3. Click **"Execute"**.
4. The system stores the file securely, generates a SHA-256 deduplication fingerprint, and initializes `status: "intake"`.

---

### Step 4: AI Extraction & Review

For non-electronic PDF/image invoices:
1. Expand **`POST /invoices/{invoice_id}/extract`**, pass your `invoice_id`, and click **"Execute"**.
2. SmartAP India's multimodal engine parses the document and sets `status: "extracted"` (or `"needs_review"` if confidence is below 85%).
3. To inspect extracted fields and confidence scores:
   - Call **`GET /invoices/{invoice_id}/extracted-data`**.
4. To confirm or correct any field values:
   - Call **`POST /invoices/{invoice_id}/confirm`** with the finalized amounts.
   - *Every confirmation trains the layout memory. After 3 confirmations for a vendor, extraction becomes touchless!*

---

### Step 5: Execute India Statutory Compliance Gate

Run the statutory compliance engine before matching or approval:
1. Expand **`POST /invoices/{invoice_id}/check-compliance`**, enter `invoice_id`, and click **"Execute"**.
2. The engine executes 5 critical Indian tax validations simultaneously:
   - **`GSTIN_ACTIVE`**: Queries live GSTN registry to verify vendor status is ACTIVE (not CANCELLED or SUSPENDED).
   - **`GSTIN_CHECKSUM`**: Verifies 15th-character weighted Luhn-36 check digit.
   - **`POS_TAX_TYPE`**: Compares buyer state code vs supplier state code to ensure CGST+SGST was charged for intra-state supplies, or IGST for inter-state supplies.
   - **`IRN_VALIDATION`**: Validates 64-character SHA-256 hash format for e-invoices.
   - **`MSME_43BH`**: Verifies payment deadline under Section 15 of MSMED Act (15 days unwritten, max 45 days written) to prevent tax deduction disallowances.
   - **`TDS_APPLICABILITY`**: Determines withholding section (e.g. 194C, 194J) based on the 4th character of PAN, checks statutory threshold exemption (₹30,000), and computes TDS liability.
3. If all checks pass, invoice status advances to **`compliance_passed`**.

---

### Step 6: Run 2-Way & 3-Way Matching Engine

Reconcile invoices against Purchase Orders (POs) and Goods Receipt Notes (GRNs):
1. **Ingest PO**: Expand **`POST /purchase-orders`**, enter PO number, vendor ID, line items, and authorized unit rates.
2. **Ingest GRN**: Expand **`POST /goods-receipts`**, enter accepted warehouse quantities (`quantity_accepted`).
3. **Execute Matching**:
   - Expand **`POST /invoices/{invoice_id}/match`**, click **"Execute"**.
   - The engine performs hierarchical matching (Item Code $\to$ HSN $\to$ Description) and checks configured percentage and absolute tolerances.
   - The engine tracks consumed line quantities to prevent cumulative over-billing.
4. On success, invoice status advances to **`matched`**.

---

### Step 7: Multi-Tier Approval & One-Click Sign-Off

Route matched invoices through financial authorization chains:
1. **Configure Policy**: Expand **`POST /approval-policies`** to set tier thresholds (e.g. ₹0–₹1,00,000 $\to$ AP Manager; ₹1,00,000+ $\to$ CFO).
2. **Submit for Approval**:
   - Expand **`POST /invoices/{invoice_id}/submit-for-approval`**, click **"Execute"**.
   - Invoice transitions to **`pending_approval`**.
   - Cryptographically signed single-use action tokens are created for each step.
3. **Approver Decision Paths**:
   - **Portal Sign-Off**: The assigned approver calls **`POST /approval-steps/{step_id}/action`** with `action: "APPROVE"`.
   - **Remote Email Sign-Off**: Executives can click their email link which invokes **`POST /approval-tokens/{token}/execute`**, authorizing the bill without logging in.
4. When the final step approves, invoice status flips to **`approved`**.

---

### Step 8: Post Balanced Journal Voucher to ERP

Once an invoice is approved, post it into your ERP general ledger:
1. **Preview Double-Entry Accounting**:
   - Expand **`GET /invoices/{invoice_id}/journal-preview`**, click **"Execute"**.
   - Inspect balanced debits and credits:
     - **Debits**: Expense Ledger (`taxable_amount`), Input Tax Credit ledgers (`Input CGST`, `Input SGST`, `Input IGST`).
     - **Credits**: `TDS Payable - Sec 194C` (statutory withholding), Vendor Accounts Payable (`net_payable`).
     - **Round Off Entry**: Automatically balances minor round-off differences ($\le ₹1.00$).
2. **Configure ERP Adapter**:
   - Expand **`POST /erp/configs`**, select `tally_prime`, `sap_b1`, `generic_json`, or `generic_csv`.
3. **Execute Posting**:
   - Expand **`POST /invoices/{invoice_id}/post-to-erp`**, click **"Execute"**.
   - The invoice posts idempotently (duplicate postings are blocked by partial unique database indexes).
   - Remote reference number is stored, and invoice locks into terminal status **`posted`**.

---

## 5. Nightly Reconciliation & Analytics

### GSTR-2B Auto-Reconciliation & ITC Defense
Under Section 16(2)(aa) of the CGST Act, buyers cannot claim Input Tax Credit unless the supplier has uploaded the invoice to the GST portal.
1. Upload monthly portal statement: **`POST /reconciliation/gstr2b/upload`**.
2. Run auto-reconciliation: **`POST /reconciliation/run?filing_period=11-2026`**.
3. Reconciles purchase ledger against GSTR-2B into 4 statutory buckets:
   - **`EXACT_MATCH`**: 100% matched; ITC is safe to claim.
   - **`AMOUNT_MISMATCH`**: Tax numbers differ; flags ITC variance.
   - **`MISSING_IN_GSTR2B`**: Present in books but supplier hasn't filed; payment withheld automatically.
   - **`MISSING_IN_BOOKS`**: Present on portal but invoice is missing internally.

### MSME Section 43B(h) Countdown Scanner
Call **`POST /reconciliation/msme-escalate`** to perform an automated sweep across all pending bills from Micro & Small enterprises, highlighting warning accounts ($\le 7$ days remaining) and breached accounts to prevent tax audit disallowances.

### Real-Time Financial Aging & AP Queue Dashboards
- **AP Queue Summary**: **`GET /analytics/overview`** (total liabilities, touchless automation rate, stage counts).
- **5-Tier Aging**: **`GET /analytics/aging`** (`0-15 days`, `16-30 days`, `31-45 days`, `46-60 days`, `over 60 days`).
- **Statutory Risk View**: **`GET /analytics/compliance`** (quantifies total ITC at risk and MSME liability at risk).

---

## 6. Immutable Audit Trail

Every single operation in SmartAP India is permanently recorded in a PostgreSQL-level immutable table (`audit_events`).
- A PostgreSQL database trigger (`audit_events_no_update_delete`) physically blocks any attempt to edit or delete audit rows.
- Administrators can audit the complete chain of custody by calling **`GET /audit-events`**.

---

## 7. Troubleshooting & Common Questions

| Issue | Cause | Solution |
|---|---|---|
| **401 Unauthorized** | Missing or expired token. | Call `POST /auth/login` or `POST /tenants/bootstrap`, copy token, and set it via the green **"Authorize"** button in Swagger UI. |
| **403 Forbidden** | User role does not have permission for this action. | Ensure user role is `admin` or matching the step's `approver_role`. |
| **409 Conflict** | Duplicate file or invoice number detected. | SmartAP India checks SHA-256 hashes on upload. Check `existing_document_id` in response. |
| **413 Payload Too Large** | Uploaded file exceeds 25MB limit. | Compress or optimize PDF/image before uploading. |
| **422 Unprocessable Content** | Malformed date format or invalid e-invoice payload. | Ensure date is valid `DD/MM/YYYY` or `YYYY-MM-DD` and IRN is 64 characters hex. |
| **Compliance Failed (POS)** | Tax type mismatch. | Intra-state supplies (same state code) must have CGST+SGST. Inter-state supplies must have IGST. |
| **Unbalanced Journal Voucher** | Line items drift from total amount by $> ₹1.00$. | Verify invoice line items match the total amount. Differences $\le ₹1.00$ are automatically balanced by the Round Off ledger. |
| **ERP Double-Posting Blocked** | Invoice was already posted. | SmartAP India enforces idempotency. Check historical record at `GET /invoices/{id}/erp-posting`. |

---
*SmartAP India — Production-Ready Indian AP Automation & Statutory Compliance Platform*

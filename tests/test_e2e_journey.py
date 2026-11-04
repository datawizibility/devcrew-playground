import datetime
from decimal import Decimal
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_complete_ap_lifecycle_e2e(test_database):
    """
    End-to-End Quality Control Journey Test:
    Intake -> Compliance Gate -> 3-Way Matching -> Multi-Tier Approval (Tokenized)
    -> ERP Posting (Tally XML) -> Dashboards & Aging -> GSTR-2B ITC Reconciliation -> Audit Trail.
    """
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # =====================================================================
        # 1. Tenant Bootstrap & Authentication
        # =====================================================================
        bootstrap_payload = {
            "name": "Bharat Precision Engineering Ltd",
            "admin_email": "admin@bharatprecision.test",
            "admin_password": "BharatSecurePass2026!",
        }
        resp = await client.post("/tenants/bootstrap", json=bootstrap_payload)
        assert resp.status_code == 201, resp.text
        boot_data = resp.json()
        tenant_id = boot_data["tenant_id"]
        admin_token = boot_data["access_token"]
        headers = {"Authorization": f"Bearer {admin_token}"}

        # =====================================================================
        # 2. Vendor Master Onboarding (MSME Udyam Supplier)
        # =====================================================================
        vendor_payload = {
            "legal_name": "Kirloskar Spares & Tools Pvt Ltd",
            "gstin": "27AAPFU0939F1ZV",  # Valid Maharashtra Luhn-36 GSTIN
            "pan": "AAPFU0939F",         # Company PAN (4th char 'C' or 'F')
            "udyam_number": "UDYAM-MH-01-0099887",
            "is_msme": True,
            "email": "billing@kirloskarspares.test",
        }
        resp = await client.post("/vendors", json=vendor_payload, headers=headers)
        assert resp.status_code == 201, resp.text
        vendor = resp.json()
        vendor_id = vendor["id"]

        # =====================================================================
        # 3. Purchase Order & Goods Receipt Ingestion
        # =====================================================================
        po_payload = {
            "po_number": "PO-2026-8801",
            "vendor_id": vendor_id,
            "po_date": datetime.date.today().isoformat(),
            "currency": "INR",
            "taxable_amount": 100000.00,
            "tax_amount": 18000.00,
            "total_amount": 118000.00,
            "lines": [
                {
                    "line_number": 1,
                    "item_code": "SPARE-ACT-01",
                    "item_description": "Industrial Pneumatic Actuator",
                    "hsn_code": "8481",
                    "quantity": 10.0,
                    "unit_price": 10000.00,
                    "tax_rate": 18.00,
                    "taxable_amount": 100000.00,
                    "cgst_amount": 9000.00,
                    "sgst_amount": 9000.00,
                    "igst_amount": 0.00,
                    "total_amount": 118000.00,
                }
            ],
        }
        resp = await client.post("/purchase-orders", json=po_payload, headers=headers)
        assert resp.status_code == 201, resp.text
        po_data = resp.json()
        po_id = po_data["id"]

        grn_payload = {
            "grn_number": "GRN-2026-8801",
            "po_id": po_id,
            "vendor_id": vendor_id,
            "receipt_date": datetime.date.today().isoformat(),
            "lines": [
                {
                    "line_number": 1,
                    "item_code": "SPARE-ACT-01",
                    "item_description": "Industrial Pneumatic Actuator",
                    "quantity_received": 10.0,
                    "quantity_accepted": 10.0,
                    "quantity_rejected": 0.0,
                }
            ],
        }
        resp = await client.post("/goods-receipts", json=grn_payload, headers=headers)
        assert resp.status_code == 201, resp.text

        # Configure 2% price and ₹50 rounding matching tolerance
        tol_payload = {
            "price_pct_tolerance": 2.00,
            "quantity_pct_tolerance": 0.00,
            "absolute_amount_tolerance": 50.00,
        }
        resp = await client.post("/matching/tolerances", json=tol_payload, headers=headers)
        assert resp.status_code in [200, 201], resp.text

        # =====================================================================
        # 4. Deterministic E-Invoice Intake
        # =====================================================================
        e_inv_payload = {
            "data": {
                "DocDtls": {
                    "Typ": "INV",
                    "No": "INV-2026-B01",
                    "Dt": datetime.date.today().strftime("%d/%m/%Y"),
                },
                "SellerDtls": {
                    "Gstin": "27AAPFU0939F1ZV",
                    "LglNm": "Kirloskar Spares & Tools Pvt Ltd",
                    "Pan": "AAPFU0939F",
                },
                "BuyerDtls": {
                    "Gstin": "27AABCB1234A1Z0",  # Same state code 27 MH -> Intra-state
                    "LglNm": "Bharat Precision Engineering Ltd",
                },
                "ValDtls": {
                    "AssVal": 100000.00,
                    "CgstVal": 9000.00,
                    "SgstVal": 9000.00,
                    "IgstVal": 0.00,
                    "TotInvVal": 118000.00,
                },
                "ItemList": [
                    {
                        "SlNo": "1",
                        "PrdDesc": "Industrial Pneumatic Actuator",
                        "HsnCd": "8481",
                        "Qty": 10.0,
                        "UnitPrice": 10000.00,
                        "AssAmt": 100000.00,
                        "GstRt": 18.00,
                        "CgstAmt": 9000.00,
                        "SgstAmt": 9000.00,
                        "IgstAmt": 0.00,
                        "TotItemVal": 118000.00,
                    }
                ],
                "Irn": "f" * 64,  # 64-char valid hexadecimal IRN
            }
        }
        resp = await client.post("/invoices/json", json=e_inv_payload, headers=headers)
        assert resp.status_code == 201, resp.text
        inv_data = resp.json()
        invoice_id = inv_data["invoice_id"]
        assert inv_data["status"] == "extracted"
        assert inv_data["is_e_invoice"] is True

        # =====================================================================
        # 5. India Statutory Compliance Gate Evaluation
        # =====================================================================
        resp = await client.post(f"/invoices/{invoice_id}/check-compliance", headers=headers)
        assert resp.status_code == 200, resp.text
        comp_results = resp.json()
        assert len(comp_results) >= 4

        # Verify compliance passed (GSTN active, intra-state CGST+SGST, valid IRN, MSME safe, TDS calculated)
        resp = await client.get(f"/invoices/{invoice_id}", headers=headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "compliance_passed"

        # =====================================================================
        # 6. 3-Way Line Matching Engine
        # =====================================================================
        resp = await client.post(
            f"/invoices/{invoice_id}/match",
            json={"po_id": po_id, "match_type": "3_WAY"},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        match_res = resp.json()
        assert match_res["status"] == "MATCHED"
        assert match_res["is_matched"] is True

        # Verify invoice status advanced to 'matched'
        resp = await client.get(f"/invoices/{invoice_id}", headers=headers)
        assert resp.json()["status"] == "matched"

        # =====================================================================
        # 7. Multi-Tier Approval Policy & Cryptographic One-Click Sign-Off
        # =====================================================================
        # Create approval policy
        policy_payload = {
            "name": "Standard AP Approval Policy",
            "min_amount": 0.00,
            "max_amount": 500000.00,
            "rules": [
                {
                    "step_number": 1,
                    "name": "L1 AP Manager",
                    "approver_role": "admin",
                },
                {
                    "step_number": 2,
                    "name": "L2 Finance Director",
                    "approver_role": "admin",
                },
            ],
        }
        resp = await client.post("/approval-policies", json=policy_payload, headers=headers)
        assert resp.status_code == 201, resp.text

        # Submit invoice for approval
        resp = await client.post(f"/invoices/{invoice_id}/submit-for-approval", headers=headers)
        assert resp.status_code == 200, resp.text
        app_status = resp.json()
        assert app_status["status"] == "PENDING"
        steps = app_status["steps"]
        assert len(steps) == 2

        # Step 1: In-portal approval by L1
        step1_id = steps[0]["id"]
        resp = await client.post(
            f"/approval-steps/{step1_id}/action",
            json={"action": "APPROVE", "notes": "PO and GRN verified, clean goods"},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text

        # Query updated status: Step 2 is now active with action_token
        resp = await client.get(f"/invoices/{invoice_id}/approval-status", headers=headers)
        assert resp.status_code == 200, resp.text
        app_status2 = resp.json()
        step2 = app_status2["steps"][1]
        assert step2["status"] == "PENDING"
        step2_token = step2["action_token"]
        assert step2_token is not None

        # Step 2: Remote one-click email approval via action_token (no auth header needed)
        resp = await client.post(
            f"/approval-tokens/{step2_token}/execute",
            json={"action": "APPROVE", "notes": "CFO approved via mobile one-click email"},
        )
        assert resp.status_code == 200, resp.text

        # Verify final invoice status is now 'approved'
        resp = await client.get(f"/invoices/{invoice_id}", headers=headers)
        assert resp.json()["status"] == "approved"

        # =====================================================================
        # 8. Double-Entry Journal Voucher & ERP Posting (Tally Prime)
        # =====================================================================
        # Preview balanced journal voucher
        resp = await client.get(f"/invoices/{invoice_id}/journal-preview", headers=headers)
        assert resp.status_code == 200, resp.text
        jv = resp.json()
        assert jv["is_balanced"] is True
        assert float(jv["total_debit"]) == float(jv["total_credit"])

        # Configure Tally Prime adapter
        erp_cfg_payload = {
            "erp_type": "TALLY_PRIME",
            "adapter_name": "Tally Prime Live Connector",
            "is_active": True,
            "settings": {"company_name": "Bharat Precision Engineering Ltd"},
        }
        resp = await client.post("/erp/configs", json=erp_cfg_payload, headers=headers)
        assert resp.status_code == 201, resp.text
        erp_cfg_id = resp.json()["id"]

        # Post approved invoice to ERP
        resp = await client.post(
            f"/invoices/{invoice_id}/post-to-erp",
            json={"erp_config_id": erp_cfg_id},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        post_res = resp.json()
        assert post_res["status"] == "SUCCESS"
        assert post_res["erp_reference"] is not None

        # Verify terminal status 'posted'
        resp = await client.get(f"/invoices/{invoice_id}", headers=headers)
        assert resp.json()["status"] == "posted"

        # =====================================================================
        # 9. Operational Dashboards & Analytics
        # =====================================================================
        # Queue overview: 1 invoice posted, 100% touchless rate
        resp = await client.get("/analytics/overview", headers=headers)
        assert resp.status_code == 200, resp.text
        overview = resp.json()
        assert overview["total_invoices"] == 1
        assert float(overview["total_payable_amount"]) == 118000.00
        assert overview["by_status"]["posted"]["count"] == 1
        assert float(overview["touchless"]["touchless_rate_pct"]) == 100.00

        # Financial Aging: In 0-15 days bucket
        resp = await client.get("/analytics/aging", headers=headers)
        assert resp.status_code == 200, resp.text
        aging = resp.json()
        assert aging["total_count"] == 1
        assert aging["buckets"]["0_15_days"]["count"] == 1
        assert float(aging["buckets"]["0_15_days"]["total_amount"]) == 118000.00

        # Statutory Compliance Analytics: MSME safe, 0 ITC at risk, TDS tracked
        resp = await client.get("/analytics/compliance", headers=headers)
        assert resp.status_code == 200, resp.text
        comp_dash = resp.json()
        assert float(comp_dash["itc_at_risk"]["total_itc_at_risk"]) == 0.00
        assert len(comp_dash["tds_quarterly"]) >= 1

        # =====================================================================
        # 10. Nightly GSTR-2B ITC Auto-Reconciliation
        # =====================================================================
        # Ingest GSTR-2B statement from portal
        gstr2b_data = {
            "filing_period": "11-2026",
            "data": {
                "b2b": [
                    {
                        "ctin": "27AAPFU0939F1ZV",
                        "cname": "Kirloskar Spares & Tools Pvt Ltd",
                        "inv": [
                            {
                                "inum": "INV-2026-B01",
                                "idt": datetime.date.today().strftime("%d-%m-%Y"),
                                "val": 118000.00,
                                "inv_typ": "R",
                                "itcavl": "Y",
                                "items": [
                                    {
                                        "num": 1,
                                        "txval": 100000.00,
                                        "camt": 9000.00,
                                        "samt": 9000.00,
                                        "iamt": 0.00,
                                    }
                                ],
                            }
                        ],
                    }
                ]
            },
        }
        resp = await client.post("/reconciliation/gstr2b/upload", json=gstr2b_data, headers=headers)
        assert resp.status_code == 201, resp.text

        # Run automated reconciliation sweep
        resp = await client.post("/reconciliation/run", json={"filing_period": "11-2026"}, headers=headers)
        assert resp.status_code == 200, resp.text
        recon_run = resp.json()
        assert recon_run["total_records"] == 1
        assert recon_run["exact_matches"] == 1
        assert float(recon_run["itc_eligible_tax"]) == 18000.00
        assert float(recon_run["itc_at_risk_tax"]) == 0.00

        # Query summary
        resp = await client.get("/reconciliation/summary?filing_period=11-2026", headers=headers)
        assert resp.status_code == 200, resp.text
        recon_summary = resp.json()
        assert recon_summary["exact_matches"] == 1
        assert recon_summary["records"][0]["match_status"] == "EXACT_MATCH"
        assert recon_summary["records"][0]["itc_eligible"] is True

        # =====================================================================
        # 11. Immutable Audit Trail Verification
        # =====================================================================
        resp = await client.get("/audit-events", headers=headers)
        assert resp.status_code == 200, resp.text
        audit_events = resp.json()
        actions = [a["action"] for a in audit_events]

        assert "vendor.created" in actions
        assert "invoice.uploaded" in actions
        assert "invoice.compliance_checked" in actions
        assert "invoice.matched" in actions
        assert "invoice.approved" in actions
        assert "invoice.posted_to_erp" in actions
        assert "reconciliation.completed" in actions

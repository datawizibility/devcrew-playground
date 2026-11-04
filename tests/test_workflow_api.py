import datetime
from decimal import Decimal
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Tenant, User, Vendor, Invoice
from app.security import create_access_token, hash_password


@pytest.fixture
async def workflow_api_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="WorkflowApiCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            ap_user = User(
                tenant_id=tenant.id,
                email="ap@workflowapi.test",
                password_hash=hash_password("APPass123!"),
                role="ap_team",
            )
            approver_user = User(
                tenant_id=tenant.id,
                email="head@workflowapi.test",
                password_hash=hash_password("ApproverPass123!"),
                role="approver",
            )
            session.add_all([ap_user, approver_user])
            await session.flush()

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Reliable Industrial Corp",
                gstin="27AAPCS1234A1Z5",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-API-WF-001",
                total_amount=Decimal("85000.00"),
                status="matched",
            )
            session.add(invoice)
            await session.flush()

            t_id = tenant.id
            ap_id = ap_user.id
            appr_id = approver_user.id
            inv_id = invoice.id

    token_ap = create_access_token(tenant_id=t_id, user_id=ap_id, role="ap_team")
    token_appr = create_access_token(tenant_id=t_id, user_id=appr_id, role="approver")

    return {
        "tenant_id": t_id,
        "ap_user_id": ap_id,
        "approver_user_id": appr_id,
        "invoice_id": inv_id,
        "token_ap": token_ap,
        "token_appr": token_appr,
    }


async def test_workflow_api_end_to_end(workflow_api_setup):
    token_ap = workflow_api_setup["token_ap"]
    token_appr = workflow_api_setup["token_appr"]
    inv_id = workflow_api_setup["invoice_id"]
    headers_ap = {"Authorization": f"Bearer {token_ap}"}
    headers_appr = {"Authorization": f"Bearer {token_appr}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        # 1. Create Approval Policy
        policy_payload = {
            "name": "Standard OpEx Policy",
            "min_amount": "0.00",
            "max_amount": "100000.00",
            "priority": 1,
            "rules": [
                {
                    "step_number": 1,
                    "approver_role": "ap_team",
                    "name": "Initial AP Check",
                },
                {
                    "step_number": 2,
                    "approver_role": "approver",
                    "name": "Manager Authorization",
                },
            ],
        }
        r_pol = await ac.post("/approval-policies", json=policy_payload, headers=headers_ap)
        assert r_pol.status_code == 201, r_pol.text
        pol_data = r_pol.json()
        assert len(pol_data["rules"]) == 2

        # 2. Submit invoice for approval
        r_sub = await ac.post(f"/invoices/{inv_id}/submit-for-approval", headers=headers_ap)
        assert r_sub.status_code == 200, r_sub.text
        req_data = r_sub.json()
        assert req_data["status"] == "PENDING"
        assert len(req_data["steps"]) == 2

        step1 = req_data["steps"][0]
        step2 = req_data["steps"][1]

        # 3. Level 1 Step Decision via Authenticated API
        r_step1 = await ac.post(
            f"/approval-steps/{step1['id']}/action",
            json={"action": "APPROVE", "decision_notes": "Matches verified"},
            headers=headers_ap,
        )
        assert r_step1.status_code == 200, r_step1.text
        step1_res = r_step1.json()
        assert step1_res["status"] == "APPROVED"

        # 4. Level 2 Step Decision via One-Click Action Token (unauthenticated email flow)
        token_step2 = step2["action_token"]
        r_token = await ac.post(
            f"/approval-tokens/{token_step2}/execute",
            json={"action": "APPROVE", "decision_notes": "Signed off via email one-click"},
        )
        assert r_token.status_code == 200, r_token.text
        token_res = r_token.json()
        assert token_res["success"] is True
        assert token_res["invoice_status"] == "approved"

        # 5. Get Approval Status
        r_stat = await ac.get(f"/invoices/{inv_id}/approval-status", headers=headers_appr)
        assert r_stat.status_code == 200
        stat_data = r_stat.json()
        assert stat_data["status"] == "APPROVED"
        assert all(s["status"] == "APPROVED" for s in stat_data["steps"])

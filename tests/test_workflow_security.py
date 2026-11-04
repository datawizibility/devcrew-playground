import datetime
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Invoice, Tenant, User
from app.models.workflow import ApprovalPolicy, ApprovalRequest, ApprovalRule
from app.security import create_access_token, hash_password
from app.services.workflow.engine import submit_invoice_for_approval
from app.services.workflow.tokens import generate_action_token


@pytest.fixture
async def workflow_security_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Security Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            # Users: Admin, Manager (approver role), Viewer
            user_admin = User(
                tenant_id=tenant.id,
                email="admin@sec.test",
                password_hash=hash_password("Pass1234!"),
                role="admin",
            )
            user_mgr = User(
                tenant_id=tenant.id,
                email="manager@sec.test",
                password_hash=hash_password("Pass1234!"),
                role="approver",
            )
            user_viewer = User(
                tenant_id=tenant.id,
                email="viewer@sec.test",
                password_hash=hash_password("Pass1234!"),
                role="viewer",
            )
            session.add_all([user_admin, user_mgr, user_viewer])
            await session.flush()

            # Policy with 2 steps: Step 1 (approver), Step 2 (admin)
            policy = ApprovalPolicy(
                tenant_id=tenant.id,
                name="Multi-Tier Policy",
                min_amount=Decimal("0.00"),
                max_amount=Decimal("500000.00"),
            )
            session.add(policy)
            await session.flush()

            rule1 = ApprovalRule(
                tenant_id=tenant.id,
                policy_id=policy.id,
                step_number=1,
                name="Manager Verification",
                approver_role="approver",
                approver_user_id=user_mgr.id,
            )
            rule2 = ApprovalRule(
                tenant_id=tenant.id,
                policy_id=policy.id,
                step_number=2,
                name="Director Sign-Off",
                approver_role="admin",
                approver_user_id=user_admin.id,
            )
            session.add_all([rule1, rule2])

            invoice = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-SEC-01",
                invoice_date=datetime.date.today(),
                status="matched",
                total_amount=Decimal("100000.00"),
            )
            session.add(invoice)
            await session.flush()

            req = await submit_invoice_for_approval(session, invoice.id, tenant.id)

            token_admin = create_access_token(tenant_id=tenant.id, user_id=user_admin.id, role="admin")
            token_mgr = create_access_token(tenant_id=tenant.id, user_id=user_mgr.id, role="approver")
            token_viewer = create_access_token(tenant_id=tenant.id, user_id=user_viewer.id, role="viewer")

    return {
        "tenant_id": tenant.id,
        "invoice_id": invoice.id,
        "request_id": req.id,
        "token_admin": token_admin,
        "token_mgr": token_mgr,
        "token_viewer": token_viewer,
        "user_mgr_id": user_mgr.id,
        "user_admin_id": user_admin.id,
        "user_viewer_id": user_viewer.id,
    }


@pytest.mark.asyncio
async def test_c1_viewer_cannot_approve_step(workflow_security_setup):
    """C1: A viewer or unauthorized role must be rejected with 403 Forbidden."""
    setup = workflow_security_setup
    inv_id = setup["invoice_id"]
    headers_viewer = {"Authorization": f"Bearer {setup['token_viewer']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Get approval status to get step 1 ID
        resp = await client.get(f"/invoices/{inv_id}/approval-status", headers=headers_viewer)
        assert resp.status_code == 200
        step1_id = resp.json()["steps"][0]["id"]

        # Viewer attempts to approve step 1
        resp_act = await client.post(
            f"/approval-steps/{step1_id}/action",
            json={"action": "APPROVE"},
            headers=headers_viewer,
        )
        assert resp_act.status_code == 403, f"Viewer must get 403, got {resp_act.status_code}"


@pytest.mark.asyncio
async def test_c2_action_token_not_leaked_in_read_api(workflow_security_setup):
    """C2: GET /invoices/{id}/approval-status must NOT expose action_token to arbitrary tenant users."""
    setup = workflow_security_setup
    inv_id = setup["invoice_id"]
    headers_viewer = {"Authorization": f"Bearer {setup['token_viewer']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/invoices/{inv_id}/approval-status", headers=headers_viewer)
        assert resp.status_code == 200
        steps = resp.json()["steps"]
        for s in steps:
            assert "action_token" not in s or s["action_token"] is None, "action_token must not be leaked via GET"


@pytest.mark.asyncio
async def test_c2_token_action_cannot_be_overridden_by_payload(workflow_security_setup):
    """C2: Signed token for APPROVE cannot be replayed as REJECT via payload tampering."""
    setup = workflow_security_setup
    tenant_id = setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            req = await session.get(ApprovalRequest, setup["request_id"])
            step1 = req.steps[0]
            # Generate a signed APPROVE token
            signed_token = generate_action_token(
                tenant_id=tenant_id,
                step_id=step1.id,
                action="APPROVE",
            )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Attempt to tamper: send REJECT in payload for an APPROVE-only signed token
        resp = await client.post(
            f"/approval-tokens/{signed_token}/execute",
            json={"action": "REJECT"},
        )
        # Must fail with 400 Bad Request (action mismatch with signed claim)
        assert resp.status_code == 400
        assert "mismatch" in resp.text.lower() or "not allowed" in resp.text.lower() or "override" in resp.text.lower()


@pytest.mark.asyncio
async def test_c3_cannot_decide_steps_out_of_sequence(workflow_security_setup):
    """C3: Step 2 cannot be approved while Step 1 is still PENDING."""
    setup = workflow_security_setup
    inv_id = setup["invoice_id"]
    headers_admin = {"Authorization": f"Bearer {setup['token_admin']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/invoices/{inv_id}/approval-status", headers=headers_admin)
        steps = resp.json()["steps"]
        step2_id = steps[1]["id"]

        # Admin tries to approve step 2 directly
        resp_act = await client.post(
            f"/approval-steps/{step2_id}/action",
            json={"action": "APPROVE"},
            headers=headers_admin,
        )
        assert resp_act.status_code == 400
        assert "sequence" in resp_act.text.lower() or "step 1" in resp_act.text.lower()

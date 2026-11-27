import datetime
import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Invoice, Tenant, User
from app.models.workflow import ApprovalPolicy, ApprovalRule
from app.security import create_access_token, hash_password
from app.services.compliance.runner import run_compliance_gate
from app.services.extraction import run_extraction_pipeline
from app.services.matching.runner import run_matching_pipeline
from app.services.workflow.engine import execute_step_action, submit_invoice_for_approval


@pytest.fixture
async def rbac_test_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            t = Tenant(name="RBAC & State Integrity Tenant")
            session.add(t)
            await session.flush()
            t_id = t.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)

            u_admin = User(
                tenant_id=t_id, email="admin@rbac.test", password_hash=hash_password("Pass123!"), role="admin"
            )
            u_ap = User(tenant_id=t_id, email="ap@rbac.test", password_hash=hash_password("Pass123!"), role="ap_team")
            u_appr = User(
                tenant_id=t_id, email="approver@rbac.test", password_hash=hash_password("Pass123!"), role="approver"
            )
            u_view = User(
                tenant_id=t_id, email="viewer@rbac.test", password_hash=hash_password("Pass123!"), role="viewer"
            )

            session.add_all([u_admin, u_ap, u_appr, u_view])
            await session.flush()

            u_admin_id = u_admin.id
            u_ap_id = u_ap.id
            u_appr_id = u_appr.id
            u_view_id = u_view.id

    token_admin = create_access_token(tenant_id=t_id, user_id=u_admin_id, role="admin")
    token_ap = create_access_token(tenant_id=t_id, user_id=u_ap_id, role="ap_team")
    token_appr = create_access_token(tenant_id=t_id, user_id=u_appr_id, role="approver")
    token_view = create_access_token(tenant_id=t_id, user_id=u_view_id, role="viewer")

    return {
        "tenant_id": t_id,
        "admin": {"id": u_admin_id, "token": token_admin},
        "ap": {"id": u_ap_id, "token": token_ap},
        "approver": {"id": u_appr_id, "token": token_appr},
        "viewer": {"id": u_view_id, "token": token_view},
    }


@pytest.mark.asyncio
async def test_c1_segregation_of_duties_self_approval_blocked(rbac_test_setup):
    """C1: Submitter cannot approve their own invoice, and ap_team never receives action_token."""
    setup = rbac_test_setup
    t_id = setup["tenant_id"]
    ap_user_id = setup["ap"]["id"]
    approver_user_id = setup["approver"]["id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            inv = Invoice(
                tenant_id=t_id,
                invoice_number="INV-C1-SOD-001",
                invoice_date=datetime.date.today(),
                total_amount=Decimal("50000.00"),
                taxable_amount=Decimal("50000.00"),
                status="matched",
            )
            session.add(inv)
            await session.flush()
            inv_id = inv.id

            # Create policy with approver user assigned
            policy = ApprovalPolicy(tenant_id=t_id, name="SOD Policy", min_amount=Decimal("0.00"))
            rule = ApprovalRule(
                tenant_id=t_id,
                step_number=1,
                approver_role="approver",
                approver_user_id=approver_user_id,
                name="Step 1",
            )
            policy.rules.append(rule)
            session.add(policy)
            await session.flush()

    # 1. API submission by ap_team: action_token MUST be redacted (None)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post(
            f"/invoices/{inv_id}/submit-for-approval",
            headers={"Authorization": f"Bearer {setup['ap']['token']}"},
        )
        assert res.status_code == 200
        data = res.json()
        assert len(data["steps"]) == 1
        assert data["steps"][0]["action_token"] is None, "action_token must be redacted for ap_team submitter"
        step_id = uuid.UUID(data["steps"][0]["id"])

    # 2. Submitter attempting to self-approve via execute_step_action must raise PermissionError
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            with pytest.raises(PermissionError, match="Segregation of duties"):
                await execute_step_action(
                    session=session,
                    step_id=step_id,
                    tenant_id=t_id,
                    action="APPROVE",
                    actor_user_id=ap_user_id,
                    actor_role="ap_team",
                )


@pytest.mark.asyncio
async def test_c2_cancelled_approval_request_steps_not_executable(rbac_test_setup):
    """C2: Steps on a CANCELLED approval request cannot be executed to approve an invoice."""
    setup = rbac_test_setup
    t_id = setup["tenant_id"]
    ap_user_id = setup["ap"]["id"]
    approver_user_id = setup["approver"]["id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            inv = Invoice(
                tenant_id=t_id,
                invoice_number="INV-C2-CANCEL-001",
                total_amount=Decimal("25000.00"),
                status="matched",
            )
            session.add(inv)
            await session.flush()
            inv_id = inv.id

            # First submission
            req1 = await submit_invoice_for_approval(session, inv_id, t_id, ap_user_id)
            stale_step = req1.steps[0]
            stale_step_id = stale_step.id

            # Second submission (cancels old request)
            await submit_invoice_for_approval(session, inv_id, t_id, ap_user_id)
            assert req1.status == "CANCELLED"
            assert stale_step.status == "CANCELLED"

            # Attempting to execute action on the stale step of the CANCELLED request must raise ValueError
            with pytest.raises(ValueError, match="already been decided|CANCELLED|not PENDING"):
                await execute_step_action(
                    session=session,
                    step_id=stale_step_id,
                    tenant_id=t_id,
                    action="APPROVE",
                    actor_user_id=approver_user_id,
                    actor_role="approver",
                )


@pytest.mark.asyncio
async def test_c3_pending_approval_regression_blocked(rbac_test_setup):
    """C3: Invoices in 'pending_approval' status cannot be regressed by compliance, matching, or extraction."""
    setup = rbac_test_setup
    t_id = setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            inv = Invoice(
                tenant_id=t_id,
                invoice_number="INV-C3-LOCK-001",
                total_amount=Decimal("80000.00"),
                status="pending_approval",
            )
            session.add(inv)
            await session.flush()
            inv_id = inv.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)

            # 1. Rerunning compliance gate must NOT change status out of pending_approval
            await run_compliance_gate(session, inv_id, t_id)
            inv = await session.get(Invoice, inv_id)
            assert inv.status == "pending_approval"

            # 2. Rerunning matching pipeline must NOT change status out of pending_approval
            await run_matching_pipeline(session, inv_id, t_id)
            inv = await session.get(Invoice, inv_id)
            assert inv.status == "pending_approval"

            # 3. Rerunning extraction on locked invoice must raise ValueError
            with pytest.raises(ValueError, match="locked status"):
                await run_extraction_pipeline(session, inv_id)


@pytest.mark.asyncio
async def test_c5_viewer_role_blocked_on_mutating_routes(rbac_test_setup):
    """C5: Viewer role receives HTTP 403 on all mutating operations."""
    setup = rbac_test_setup
    headers_viewer = {"Authorization": f"Bearer {setup['viewer']['token']}"}
    dummy_uuid = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Upload invoice
        r1 = await ac.post(
            "/invoices/upload",
            files={"file": ("test.pdf", b"%PDF-1.4 dummy", "application/pdf")},
            headers=headers_viewer,
        )
        assert r1.status_code == 403

        # 2. Extract invoice
        r2 = await ac.post(f"/invoices/{dummy_uuid}/extract", headers=headers_viewer)
        assert r2.status_code == 403

        # 3. Check compliance
        r3 = await ac.post(f"/invoices/{dummy_uuid}/check-compliance", headers=headers_viewer)
        assert r3.status_code == 403

        # 4. Post to ERP
        r4 = await ac.post(f"/invoices/{dummy_uuid}/post-to-erp", headers=headers_viewer)
        assert r4.status_code == 403

        # 5. Run reconciliation
        r5 = await ac.post("/reconciliation/run", json={"filing_period": "2026-11"}, headers=headers_viewer)
        assert r5.status_code == 403

        # 6. Create vendor
        r6 = await ac.post("/vendors", json={"legal_name": "Viewer Vendor"}, headers=headers_viewer)
        assert r6.status_code == 403


@pytest.mark.asyncio
async def test_c5_ap_team_blocked_from_admin_rule_configs(rbac_test_setup):
    """C5: ap_team role receives HTTP 403 when trying to change compliance severity or ERP configs."""
    setup = rbac_test_setup
    headers_ap = {"Authorization": f"Bearer {setup['ap']['token']}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Disabling a compliance rule requires admin
        r = await ac.post(
            "/compliance/rules",
            json={"rule_code": "GSTIN_FORMAT", "rule_name": "GSTIN Format", "is_enabled": False, "severity": "WARN"},
            headers=headers_ap,
        )
        assert r.status_code == 403

import datetime
from decimal import Decimal
import uuid
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Tenant, User, Vendor, Invoice
from app.models.workflow import ApprovalPolicy, ApprovalRule, ApprovalRequest, ApprovalStep
from app.services.workflow.engine import submit_invoice_for_approval, execute_step_action


async def test_submit_and_multi_step_approval_flow(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="FlowTestCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            ap_user = User(
                tenant_id=tenant.id,
                email="ap@flowtest.test",
                password_hash="fakehash",
                role="ap_team",
            )
            cfo_user = User(
                tenant_id=tenant.id,
                email="cfo@flowtest.test",
                password_hash="fakehash",
                role="admin",
            )
            session.add_all([ap_user, cfo_user])
            await session.flush()

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="High-Tech Components Ltd",
                gstin="27AAPCS1234A1Z5",
            )
            session.add(vendor)
            await session.flush()

            # Create 2-tier Policy (> ₹100,000 requires AP Lead + CFO)
            policy = ApprovalPolicy(
                tenant_id=tenant.id,
                name="High Value CapEx",
                min_amount=Decimal("100000.00"),
                max_amount=None,
                priority=10,
            )
            session.add(policy)
            await session.flush()

            r1 = ApprovalRule(
                tenant_id=tenant.id,
                policy_id=policy.id,
                step_number=1,
                approver_role="ap_team",
                approver_user_id=ap_user.id,
                name="AP Verification",
            )
            r2 = ApprovalRule(
                tenant_id=tenant.id,
                policy_id=policy.id,
                step_number=2,
                approver_role="admin",
                approver_user_id=cfo_user.id,
                name="CFO Executive Sign-off",
            )
            session.add_all([r1, r2])
            await session.flush()

            # Invoice with total ₹2,50,000
            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-CAPEX-99",
                total_amount=Decimal("250000.00"),
                status="matched",
            )
            session.add(invoice)
            await session.flush()

            t_id = tenant.id
            inv_id = invoice.id
            ap_id = ap_user.id
            cfo_id = cfo_user.id

    # 1. Submit invoice for approval
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            req = await submit_invoice_for_approval(
                session=session,
                invoice_id=inv_id,
                tenant_id=t_id,
                actor_user_id=ap_id,
            )
            assert req is not None
            assert req.status == "PENDING"
            assert req.current_step_number == 1
            assert len(req.steps) == 2

            inv = await session.get(Invoice, inv_id)
            assert inv.status == "pending_approval"

            step1_id = req.steps[0].id
            step2_id = req.steps[1].id

    # 2. Level 1 AP approval
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            s1, req = await execute_step_action(
                session=session,
                step_id=step1_id,
                tenant_id=t_id,
                action="APPROVE",
                actor_user_id=ap_id,
                decision_notes="All invoice lines verified against PO and GRN",
            )
            assert s1.status == "APPROVED"
            assert req.status == "PENDING"
            assert req.current_step_number == 2

            inv = await session.get(Invoice, inv_id)
            assert inv.status == "pending_approval"  # Still pending CFO

    # 3. Level 2 CFO final approval
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            s2, req = await execute_step_action(
                session=session,
                step_id=step2_id,
                tenant_id=t_id,
                action="APPROVE",
                actor_user_id=cfo_id,
                decision_notes="Budget authorized",
            )
            assert s2.status == "APPROVED"
            assert req.status == "APPROVED"

            inv = await session.get(Invoice, inv_id)
            assert inv.status == "approved"  # Fully approved!


async def test_rejection_terminates_workflow(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="RejectTestCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="approver@rejecttest.test",
                password_hash="fakehash",
                role="approver",
            )
            session.add(user)
            await session.flush()

            policy = ApprovalPolicy(
                tenant_id=tenant.id,
                name="Standard Policy",
                min_amount=Decimal("0.00"),
            )
            session.add(policy)
            await session.flush()

            r = ApprovalRule(
                tenant_id=tenant.id,
                policy_id=policy.id,
                step_number=1,
                approver_role="approver",
                name="General Approval",
            )
            session.add(r)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-REJ-01",
                total_amount=Decimal("45000.00"),
                status="matched",
            )
            session.add(invoice)
            await session.flush()

            t_id = tenant.id
            inv_id = invoice.id
            u_id = user.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            req = await submit_invoice_for_approval(
                session=session,
                invoice_id=inv_id,
                tenant_id=t_id,
                actor_user_id=u_id,
            )
            step_id = req.steps[0].id

    # Reject
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            s, req = await execute_step_action(
                session=session,
                step_id=step_id,
                tenant_id=t_id,
                action="REJECT",
                actor_user_id=u_id,
                decision_notes="Incorrect billing entity",
            )
            assert s.status == "REJECTED"
            assert req.status == "REJECTED"

            inv = await session.get(Invoice, inv_id)
            assert inv.status == "rejected"

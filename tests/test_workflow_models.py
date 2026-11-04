import datetime
from decimal import Decimal
import uuid
import pytest
from sqlalchemy import text

from app.db import SessionLocal, set_tenant
from app.models import Tenant, User, Vendor, Invoice
from app.models.workflow import (
    ApprovalPolicy,
    ApprovalRule,
    ApprovalRequest,
    ApprovalStep,
)


async def test_workflow_models_and_rls(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="WorkflowTestCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="lead@workflowtest.test",
                password_hash="fakehash",
                role="approver",
            )
            session.add(user)
            await session.flush()

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Industrial Works",
                gstin="27AAPCS1234A1Z5",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-WF-001",
                total_amount=Decimal("150000.00"),
                status="matched",
            )
            session.add(invoice)
            await session.flush()

            # 1. Approval Policy & Rules
            policy = ApprovalPolicy(
                tenant_id=tenant.id,
                name="Mid-Value Approval Policy",
                min_amount=Decimal("50000.00"),
                max_amount=Decimal("500000.00"),
                is_active=True,
                priority=1,
            )
            session.add(policy)
            await session.flush()

            rule1 = ApprovalRule(
                tenant_id=tenant.id,
                policy_id=policy.id,
                step_number=1,
                approver_role="ap_team",
                name="AP Verification",
            )
            rule2 = ApprovalRule(
                tenant_id=tenant.id,
                policy_id=policy.id,
                step_number=2,
                approver_role="approver",
                approver_user_id=user.id,
                name="Department Head Sign-off",
            )
            session.add_all([rule1, rule2])
            await session.flush()

            # 2. Approval Request & Steps
            request = ApprovalRequest(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                policy_id=policy.id,
                status="PENDING",
                current_step_number=1,
            )
            session.add(request)
            await session.flush()

            step1 = ApprovalStep(
                tenant_id=tenant.id,
                request_id=request.id,
                step_number=1,
                approver_role="ap_team",
                status="PENDING",
                action_token="tok_secret_step_1_abc123",
            )
            step2 = ApprovalStep(
                tenant_id=tenant.id,
                request_id=request.id,
                step_number=2,
                approver_role="approver",
                approver_user_id=user.id,
                status="PENDING",
                action_token="tok_secret_step_2_xyz789",
            )
            session.add_all([step1, step2])
            await session.flush()

            t_id = tenant.id
            p_id = policy.id
            req_id = request.id
            s1_id = step1.id

    # Verify retrieval within tenant context
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)

            loaded_policy = await session.get(ApprovalPolicy, p_id)
            assert loaded_policy is not None
            assert len(loaded_policy.rules) == 2
            assert loaded_policy.rules[0].name == "AP Verification"

            loaded_req = await session.get(ApprovalRequest, req_id)
            assert loaded_req is not None
            assert len(loaded_req.steps) == 2
            assert loaded_req.steps[0].action_token == "tok_secret_step_1_abc123"

    # Verify RLS prevents access without tenant context
    async with SessionLocal() as session:
        async with session.begin():
            pol_rows = (await session.execute(text("SELECT id FROM approval_policies"))).scalars().all()
            assert pol_rows == []

            req_rows = (await session.execute(text("SELECT id FROM approval_requests"))).scalars().all()
            assert req_rows == []

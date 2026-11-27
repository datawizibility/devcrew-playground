import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Invoice, User
from app.models.workflow import (
    ApprovalPolicy,
    ApprovalRequest,
    ApprovalRule,
    ApprovalStep,
)
from app.services.audit import record_audit
from app.services.workflow.tokens import generate_action_token


async def submit_invoice_for_approval(
    session: AsyncSession,
    invoice_id: uuid.UUID,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
) -> ApprovalRequest:
    """
    Evaluates tenant approval policies and initializes multi-step approval workflow.
    Transitions invoice status to 'pending_approval'.
    """
    invoice = await session.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != tenant_id:
        raise ValueError(f"Invoice {invoice_id} not found for tenant {tenant_id}")

    total_amt = invoice.total_amount or Decimal("0.00")

    # 1. Match Active Approval Policy
    policies = (
        (
            await session.execute(
                select(ApprovalPolicy)
                .where(ApprovalPolicy.tenant_id == tenant_id, ApprovalPolicy.is_active.is_(True))
                .options(selectinload(ApprovalPolicy.rules))
                .order_by(ApprovalPolicy.priority.desc(), ApprovalPolicy.min_amount.desc())
            )
        )
        .scalars()
        .all()
    )

    matched_policy: ApprovalPolicy | None = None
    for p in policies:
        if p.min_amount <= total_amt and (p.max_amount is None or total_amt <= p.max_amount):
            matched_policy = p
            break

    # Fallback to creating a standard default policy if none configured
    if not matched_policy:
        matched_policy = ApprovalPolicy(
            tenant_id=tenant_id,
            name="Default Standard Approval",
            min_amount=Decimal("0.00"),
            is_active=True,
            priority=1,
        )
        default_rule = ApprovalRule(
            tenant_id=tenant_id,
            step_number=1,
            approver_role="approver",
            name="Lead Approval",
        )
        matched_policy.rules.append(default_rule)
        session.add(matched_policy)
        await session.flush()

    # Cancel any previous active approval requests and their steps for this invoice
    old_reqs = (
        (
            await session.execute(
                select(ApprovalRequest)
                .where(
                    ApprovalRequest.tenant_id == tenant_id,
                    ApprovalRequest.invoice_id == invoice.id,
                    ApprovalRequest.status == "PENDING",
                )
                .options(selectinload(ApprovalRequest.steps))
            )
        )
        .scalars()
        .all()
    )
    for o in old_reqs:
        o.status = "CANCELLED"
        for s in o.steps:
            if s.status == "PENDING":
                s.status = "CANCELLED"

    # Store submitter in invoice metadata for segregation-of-duties checks
    if actor_user_id is not None:
        meta = dict(invoice.raw_metadata or {})
        meta["submitter_user_id"] = str(actor_user_id)
        invoice.raw_metadata = meta

    # 2. Instantiate Approval Request & Steps
    app_req = ApprovalRequest(
        tenant_id=tenant_id,
        invoice_id=invoice.id,
        policy_id=matched_policy.id,
        status="PENDING",
        current_step_number=1,
    )

    for rule in sorted(matched_policy.rules, key=lambda r: r.step_number):
        step_id = uuid.uuid4()
        token = generate_action_token(tenant_id=tenant_id, step_id=step_id, action="APPROVE")
        step = ApprovalStep(
            id=step_id,
            tenant_id=tenant_id,
            step_number=rule.step_number,
            approver_role=rule.approver_role,
            approver_user_id=rule.approver_user_id,
            status="PENDING",
            action_token=token,
        )
        app_req.steps.append(step)

    session.add(app_req)

    # Update Invoice Status
    invoice.status = "pending_approval"
    await session.flush()

    # Immutable Audit Log
    await record_audit(
        session=session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="invoice.submitted_for_approval",
        entity_type="invoice",
        entity_id=invoice.id,
        payload={
            "request_id": str(app_req.id),
            "policy_id": str(matched_policy.id),
            "policy_name": matched_policy.name,
            "steps_count": len(app_req.steps),
            "total_amount": str(total_amt),
        },
    )

    return app_req


async def execute_step_action(
    session: AsyncSession,
    step_id: uuid.UUID,
    tenant_id: uuid.UUID,
    action: str,  # "APPROVE" or "REJECT"
    actor_user_id: uuid.UUID | None = None,
    actor_role: str | None = None,
    decision_notes: str | None = None,
) -> tuple[ApprovalStep, ApprovalRequest]:
    """
    Executes approval or rejection for a step.
    Advances workflow or completes approval, updating invoice status.
    """
    action = action.upper().strip()
    if action not in ("APPROVE", "REJECT"):
        raise ValueError(f"Invalid approval action '{action}'. Must be APPROVE or REJECT.")

    step = await session.get(ApprovalStep, step_id)
    if not step or step.tenant_id != tenant_id:
        raise ValueError(f"Approval step {step_id} not found for tenant {tenant_id}")

    if step.status != "PENDING":
        raise ValueError(f"Approval step {step_id} has already been decided ({step.status})")

    # Lock approval request row to prevent concurrent race conditions
    req_stmt = (
        select(ApprovalRequest)
        .where(ApprovalRequest.id == step.request_id, ApprovalRequest.tenant_id == tenant_id)
        .options(selectinload(ApprovalRequest.steps))
        .with_for_update()
    )
    request = (await session.execute(req_stmt)).scalar_one_or_none()
    if not request or request.tenant_id != tenant_id:
        raise ValueError("Associated approval request not found")

    if request.status != "PENDING":
        raise ValueError(f"Approval request {request.id} is {request.status}, not PENDING.")

    # Enforce sequential approval: step cannot be decided ahead of the current active step
    if step.step_number != request.current_step_number:
        raise ValueError(
            f"Step {step.step_number} cannot be decided out of sequence. Current pending step is {request.current_step_number}."
        )

    invoice = await session.get(Invoice, request.invoice_id)
    if not invoice or invoice.tenant_id != tenant_id:
        raise ValueError("Associated invoice not found")

    # Resolve actor role & admin status
    is_admin = False
    if actor_user_id is not None:
        if actor_role is None:
            user = await session.get(User, actor_user_id)
            actor_role = user.role if user else None
        is_admin = actor_role == "admin"

    # Segregation of duties: Submitter cannot approve their own invoice (admin override permitted)
    submitter_id = (invoice.raw_metadata or {}).get("submitter_user_id")
    if submitter_id and action == "APPROVE":
        if not is_admin and actor_user_id is not None and str(actor_user_id) == str(submitter_id):
            raise PermissionError("Segregation of duties violation: Submitter cannot approve their own invoice.")
        if actor_user_id is None and step.approver_user_id and str(step.approver_user_id) == str(submitter_id):
            raise PermissionError(
                "Segregation of duties violation: Submitter cannot approve their own invoice via token."
            )

    # Enforce RBAC / user authorization
    if actor_user_id is not None:
        matches_user = step.approver_user_id is not None and step.approver_user_id == actor_user_id
        matches_role = actor_role is not None and actor_role == step.approver_role
        if not (is_admin or matches_user or matches_role):
            raise PermissionError(
                f"User with role '{actor_role}' is not authorized to decide step {step.step_number} "
                f"(requires role '{step.approver_role}' or designated approver user)."
            )

    # Record Step Decision
    now = dt.datetime.now(dt.UTC)
    step.status = "APPROVED" if action == "APPROVE" else "REJECTED"
    step.decision_by_user_id = actor_user_id
    step.decision_notes = decision_notes
    step.decided_at = now

    if action == "REJECT":
        request.status = "REJECTED"
        invoice.status = "rejected"

        await record_audit(
            session=session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="invoice.rejected",
            entity_type="invoice",
            entity_id=invoice.id,
            payload={
                "step_id": str(step.id),
                "step_number": step.step_number,
                "notes": decision_notes,
            },
        )
    else:
        # Check if further pending steps exist
        pending_steps = [s for s in request.steps if s.step_number > step.step_number and s.status == "PENDING"]
        if pending_steps:
            next_step = min(pending_steps, key=lambda s: s.step_number)
            request.current_step_number = next_step.step_number

            await record_audit(
                session=session,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="workflow.step_completed",
                entity_type="invoice",
                entity_id=invoice.id,
                payload={
                    "completed_step": step.step_number,
                    "next_step": next_step.step_number,
                    "notes": decision_notes,
                },
            )
        else:
            # All steps completed!
            request.status = "APPROVED"
            invoice.status = "approved"

            await record_audit(
                session=session,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="invoice.approved",
                entity_type="invoice",
                entity_id=invoice.id,
                payload={
                    "request_id": str(request.id),
                    "policy_id": str(request.policy_id),
                    "total_amount": str(invoice.total_amount),
                    "notes": decision_notes,
                },
            )

    await session.flush()
    return step, request

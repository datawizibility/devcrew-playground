import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.db import get_db, set_tenant
from app.models import Invoice
from app.models.workflow import (
    ApprovalPolicy,
    ApprovalRequest,
    ApprovalRule,
    ApprovalStep,
)
from app.schemas.workflow import (
    ApprovalPolicyCreate,
    ApprovalPolicyRead,
    ApprovalRequestRead,
    ApprovalStepRead,
    StepActionRequest,
    TokenActionResponse,
)
from app.services.workflow.engine import (
    execute_step_action,
    submit_invoice_for_approval,
)
from app.services.workflow.tokens import verify_action_token

router = APIRouter(tags=["approvals"])


# -------------------------------------------------------------
# Approval Policies
# -------------------------------------------------------------
@router.post(
    "/approval-policies",
    response_model=ApprovalPolicyRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_approval_policy(
    payload: ApprovalPolicyCreate,
    auth: Annotated[AuthContext, Depends(require_role("admin", "finance_lead", "ap_team"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ApprovalPolicyRead:
    policy = ApprovalPolicy(
        tenant_id=auth.tenant_id,
        name=payload.name,
        description=payload.description,
        min_amount=payload.min_amount,
        max_amount=payload.max_amount,
        priority=payload.priority,
    )
    for rule_in in payload.rules:
        rule = ApprovalRule(
            tenant_id=auth.tenant_id,
            step_number=rule_in.step_number,
            approver_role=rule_in.approver_role,
            approver_user_id=rule_in.approver_user_id,
            name=rule_in.name,
        )
        policy.rules.append(rule)

    db.add(policy)
    await db.flush()
    return ApprovalPolicyRead.model_validate(policy)


@router.get(
    "/approval-policies",
    response_model=list[ApprovalPolicyRead],
)
async def list_approval_policies(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> list[ApprovalPolicyRead]:
    policies = (
        (
            await db.execute(
                select(ApprovalPolicy)
                .where(ApprovalPolicy.tenant_id == auth.tenant_id)
                .options(selectinload(ApprovalPolicy.rules))
                .order_by(ApprovalPolicy.priority.desc(), ApprovalPolicy.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [ApprovalPolicyRead.model_validate(p) for p in policies]


# -------------------------------------------------------------
# Invoice Approval Submission
# -------------------------------------------------------------
@router.post(
    "/invoices/{invoice_id}/submit-for-approval",
    response_model=ApprovalRequestRead,
)
async def submit_invoice(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ApprovalRequestRead:
    invoice = await db.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    try:
        app_req = await submit_invoice_for_approval(
            session=db,
            invoice_id=invoice_id,
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    res = ApprovalRequestRead.model_validate(app_req)
    for s in res.steps:
        # Mask action_token from submitter; only admin can see it in submission response
        if auth.role != "admin":
            s.action_token = None
    return res


# -------------------------------------------------------------
# Step Decisions
# -------------------------------------------------------------
@router.post(
    "/approval-steps/{step_id}/action",
    response_model=ApprovalStepRead,
)
async def decide_step_action(
    step_id: uuid.UUID,
    payload: StepActionRequest,
    auth: Annotated[AuthContext, Depends(require_role("admin", "approver", "finance_lead", "ap_team"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ApprovalStepRead:
    try:
        step, _ = await execute_step_action(
            session=db,
            step_id=step_id,
            tenant_id=auth.tenant_id,
            action=payload.action,
            actor_user_id=auth.user_id,
            actor_role=auth.role,
            decision_notes=payload.decision_notes,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    res = ApprovalStepRead.model_validate(step)
    is_approver = (step.approver_user_id is not None and auth.user_id == step.approver_user_id) or (
        step.approver_user_id is None and step.approver_role is not None and auth.role == step.approver_role
    )
    if auth.role != "admin" and not is_approver:
        res.action_token = None
    return res


# -------------------------------------------------------------
# One-Click Tokenized Action (Unauthenticated)
# -------------------------------------------------------------
@router.post(
    "/approval-tokens/{token}/execute",
    response_model=TokenActionResponse,
)
async def execute_token_action(
    token: str,
    payload: StepActionRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenActionResponse:
    try:
        token_data = verify_action_token(token)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    tenant_id = uuid.UUID(token_data["tenant_id"])
    step_id = uuid.UUID(token_data["step_id"])
    token_action = token_data.get("action", "APPROVE")

    # Cryptographic binding: payload cannot override signed action claim
    if payload.action and payload.action.upper() != token_action.upper():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Action mismatch: Token is bound to {token_action}, cannot override with {payload.action}",
        )
    action = token_action

    # Set RLS Tenant Context from valid verified token
    await set_tenant(db, tenant_id)

    # Verify step exists and matches token in DB
    step_check = await db.get(ApprovalStep, step_id)
    if not step_check or step_check.tenant_id != tenant_id or step_check.action_token != token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid, expired or already-used token")

    try:
        step, request = await execute_step_action(
            session=db,
            step_id=step_id,
            tenant_id=tenant_id,
            action=action,
            actor_user_id=None,
            decision_notes=payload.decision_notes or "Executed via one-click secure token",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    invoice = await db.get(Invoice, request.invoice_id)
    inv_status = invoice.status if invoice else "unknown"

    return TokenActionResponse(
        success=True,
        step_id=step.id,
        step_status=step.status,
        request_status=request.status,
        invoice_status=inv_status,
        message=f"Step {step.step_number} successfully {step.status.lower()} via action token",
    )


# -------------------------------------------------------------
# Invoice Approval Status
# -------------------------------------------------------------
@router.get(
    "/invoices/{invoice_id}/approval-status",
    response_model=ApprovalRequestRead,
)
async def get_approval_status(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ApprovalRequestRead:
    req = (
        (
            await db.execute(
                select(ApprovalRequest)
                .where(
                    ApprovalRequest.tenant_id == auth.tenant_id,
                    ApprovalRequest.invoice_id == invoice_id,
                )
                .options(selectinload(ApprovalRequest.steps))
                .order_by(ApprovalRequest.created_at.desc())
            )
        )
        .scalars()
        .first()
    )

    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No approval request found for invoice")

    invoice = await db.get(Invoice, req.invoice_id)
    submitter_id = (invoice.raw_metadata or {}).get("submitter_user_id") if invoice else None

    res = ApprovalRequestRead.model_validate(req)
    # Mask action_token unless actor is admin or an authorized non-submitter approver for that step
    for s in res.steps:
        is_approver = (s.approver_user_id is not None and auth.user_id == s.approver_user_id) or (
            s.approver_user_id is None and s.approver_role is not None and auth.role == s.approver_role
        )
        is_submitter = submitter_id is not None and str(auth.user_id) == str(submitter_id)
        if auth.role != "admin" and (not is_approver or is_submitter):
            s.action_token = None
    return res

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.models import Invoice
from app.models.compliance import ComplianceResult, ValidationRuleConfig
from app.schemas.compliance import (
    ComplianceCheckResponse,
    ComplianceResultRead,
    ValidationRuleConfigCreate,
    ValidationRuleConfigRead,
)
from app.services.compliance.runner import run_compliance_gate

router = APIRouter(tags=["compliance"])


@router.post(
    "/invoices/{invoice_id}/check-compliance",
    response_model=ComplianceCheckResponse,
)
async def check_invoice_compliance(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ComplianceCheckResponse:
    invoice = await db.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    results = await run_compliance_gate(
        session=db,
        invoice_id=invoice_id,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
    )

    # Reload invoice to get updated status
    await db.refresh(invoice)

    passed = invoice.status == "compliance_passed"
    return ComplianceCheckResponse(
        invoice_id=invoice.id,
        invoice_status=invoice.status,
        passed=passed,
        results=[ComplianceResultRead.model_validate(r) for r in results],
    )


@router.get(
    "/invoices/{invoice_id}/compliance-results",
    response_model=list[ComplianceResultRead],
)
async def get_invoice_compliance_results(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> list[ComplianceResultRead]:
    invoice = await db.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    results = (
        (
            await db.execute(
                select(ComplianceResult)
                .where(
                    ComplianceResult.tenant_id == auth.tenant_id,
                    ComplianceResult.invoice_id == invoice_id,
                )
                .order_by(ComplianceResult.created_at.asc())
            )
        )
        .scalars()
        .all()
    )

    return [ComplianceResultRead.model_validate(r) for r in results]


@router.post(
    "/compliance/rules",
    response_model=ValidationRuleConfigRead,
)
async def upsert_validation_rule_config(
    payload: ValidationRuleConfigCreate,
    auth: Annotated[AuthContext, Depends(require_role("admin"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ValidationRuleConfigRead:
    existing = (
        await db.execute(
            select(ValidationRuleConfig).where(
                ValidationRuleConfig.tenant_id == auth.tenant_id,
                ValidationRuleConfig.rule_code == payload.rule_code,
            )
        )
    ).scalar_one_or_none()

    if existing:
        existing.rule_name = payload.rule_name
        existing.is_enabled = payload.is_enabled
        existing.severity = payload.severity
        existing.parameters = payload.parameters
        rule = existing
    else:
        rule = ValidationRuleConfig(
            tenant_id=auth.tenant_id,
            rule_code=payload.rule_code,
            rule_name=payload.rule_name,
            is_enabled=payload.is_enabled,
            severity=payload.severity,
            parameters=payload.parameters,
        )
        db.add(rule)

    await db.flush()
    return ValidationRuleConfigRead.model_validate(rule)


@router.get(
    "/compliance/rules",
    response_model=list[ValidationRuleConfigRead],
)
async def list_validation_rule_configs(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> list[ValidationRuleConfigRead]:
    rules = (
        (
            await db.execute(
                select(ValidationRuleConfig)
                .where(ValidationRuleConfig.tenant_id == auth.tenant_id)
                .order_by(ValidationRuleConfig.rule_code.asc())
            )
        )
        .scalars()
        .all()
    )

    return [ValidationRuleConfigRead.model_validate(r) for r in rules]

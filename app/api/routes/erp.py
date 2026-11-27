import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.models import Invoice, Vendor
from app.models.compliance import ComplianceResult
from app.models.erp import ErpConfig, ErpPosting
from app.schemas.erp import (
    ErpConfigCreate,
    ErpConfigRead,
    ErpPostingRead,
    JournalVoucherPreview,
)
from app.services.erp.journal import generate_journal_voucher
from app.services.erp.service import post_invoice_to_erp

router = APIRouter(tags=["erp"])


# -------------------------------------------------------------
# ERP Configs
# -------------------------------------------------------------
@router.post(
    "/erp/configs",
    response_model=ErpConfigRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_erp_config(
    payload: ErpConfigCreate,
    auth: Annotated[AuthContext, Depends(require_role("admin"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ErpConfigRead:
    cfg = ErpConfig(
        tenant_id=auth.tenant_id,
        erp_type=payload.erp_type,
        adapter_name=payload.adapter_name,
        is_active=payload.is_active,
        settings=payload.settings,
    )
    db.add(cfg)
    await db.flush()
    return ErpConfigRead.model_validate(cfg)


@router.get(
    "/erp/configs",
    response_model=list[ErpConfigRead],
)
async def list_erp_configs(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> list[ErpConfigRead]:
    configs = (
        (
            await db.execute(
                select(ErpConfig).where(ErpConfig.tenant_id == auth.tenant_id).order_by(ErpConfig.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [ErpConfigRead.model_validate(c) for c in configs]


# -------------------------------------------------------------
# Journal Voucher Preview
# -------------------------------------------------------------
@router.get(
    "/invoices/{invoice_id}/journal-preview",
    response_model=JournalVoucherPreview,
)
async def preview_journal_voucher(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> JournalVoucherPreview:
    invoice = await db.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    vendor = await db.get(Vendor, invoice.vendor_id) if invoice.vendor_id else None

    compliance_results = (
        (
            await db.execute(
                select(ComplianceResult).where(
                    ComplianceResult.tenant_id == auth.tenant_id,
                    ComplianceResult.invoice_id == invoice.id,
                )
            )
        )
        .scalars()
        .all()
    )

    jv = generate_journal_voucher(invoice, vendor, compliance_results)  # type: ignore
    return JournalVoucherPreview.model_validate(jv)


# -------------------------------------------------------------
# Post to ERP
# -------------------------------------------------------------
@router.post(
    "/invoices/{invoice_id}/post-to-erp",
    response_model=ErpPostingRead,
)
async def post_to_erp(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ErpPostingRead:
    try:
        posting = await post_invoice_to_erp(
            session=db,
            invoice_id=invoice_id,
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    return ErpPostingRead.model_validate(posting)


@router.get(
    "/invoices/{invoice_id}/erp-posting",
    response_model=ErpPostingRead,
)
async def get_erp_posting(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ErpPostingRead:
    posting = (
        (
            await db.execute(
                select(ErpPosting)
                .where(
                    ErpPosting.tenant_id == auth.tenant_id,
                    ErpPosting.invoice_id == invoice_id,
                )
                .order_by(ErpPosting.created_at.desc())
            )
        )
        .scalars()
        .first()
    )

    if not posting:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No ERP posting record found for invoice")

    return ErpPostingRead.model_validate(posting)

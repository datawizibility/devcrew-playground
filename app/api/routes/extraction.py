import datetime
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.models.invoice import Invoice
from app.models.template import VendorTemplate
from app.schemas.invoice import InvoiceOut
from app.services.audit import record_audit
from app.services.extraction import run_extraction_pipeline

router = APIRouter(prefix="/invoices", tags=["extraction"])


class ConfirmExtractionRequest(BaseModel):
    invoice_number: str | None = None
    invoice_date: datetime.date | None = None
    vendor_id: uuid.UUID | None = None
    total_amount: Decimal | None = None
    taxable_amount: Decimal | None = None
    tax_amount: Decimal | None = None


@router.post("/{invoice_id}/extract", response_model=InvoiceOut)
async def extract_invoice_endpoint(
    invoice_id: uuid.UUID,
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> Invoice:
    try:
        invoice = await run_extraction_pipeline(
            session=session,
            invoice_id=invoice_id,
            actor_user_id=auth.user_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    return invoice


@router.get("/{invoice_id}/extracted-data")
async def get_extracted_data(
    invoice_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
) -> dict[str, Any]:
    stmt = select(Invoice).where(Invoice.id == invoice_id).limit(1)
    result = await session.execute(stmt)
    invoice = result.scalar_one_or_none()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return invoice.raw_metadata or {}


@router.post("/{invoice_id}/confirm", response_model=InvoiceOut)
async def confirm_extraction_endpoint(
    invoice_id: uuid.UUID,
    payload: ConfirmExtractionRequest | None = None,
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> Invoice:
    stmt = (
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(selectinload(Invoice.documents), selectinload(Invoice.lines))
    )
    result = await session.execute(stmt)
    invoice = result.scalar_one_or_none()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    if invoice.status in ("pending_approval", "approved", "posted", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot confirm invoice in locked '{invoice.status}' status",
        )

    overrides = {}
    if payload:
        data = payload.model_dump(exclude_unset=True)
        for key, val in data.items():
            if val is not None:
                setattr(invoice, key, val)
                overrides[key] = str(val) if isinstance(val, (uuid.UUID, Decimal, datetime.date)) else val

    invoice.status = "extracted"

    # Update or register vendor template based on whether overrides were needed
    if invoice.vendor_id:
        sig = f"sig_{invoice.vendor_id}"
        tpl_stmt = select(VendorTemplate).where(VendorTemplate.vendor_id == invoice.vendor_id).limit(1)
        tpl = (await session.execute(tpl_stmt)).scalar_one_or_none()

        if overrides:
            # Manual corrections indicate template cannot yet be trusted
            if tpl:
                tpl.is_trusted = False
                tpl.confirmation_count = max(0, tpl.confirmation_count - 1)
        else:
            # Clean confirmation without overrides increments trust
            if not tpl:
                tpl = VendorTemplate(
                    tenant_id=invoice.tenant_id,
                    vendor_id=invoice.vendor_id,
                    template_name="Default Layout",
                    layout_signature=sig,
                    confirmation_count=1,
                    is_trusted=False,
                )
                session.add(tpl)
            else:
                tpl.confirmation_count += 1
                if tpl.confirmation_count >= 3:
                    tpl.is_trusted = True

    await session.flush()

    await record_audit(
        session,
        tenant_id=invoice.tenant_id,
        actor_user_id=auth.user_id,
        action="invoice.confirmed",
        entity_type="invoice",
        entity_id=invoice.id,
        payload={"overrides": overrides, "status": invoice.status},
    )

    return invoice

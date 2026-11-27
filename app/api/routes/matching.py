import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.models import Invoice
from app.models.matching import (
    GoodsReceipt,
    GoodsReceiptLine,
    MatchingToleranceConfig,
    MatchRecord,
    PurchaseOrder,
    PurchaseOrderLine,
)
from app.schemas.matching import (
    GoodsReceiptCreate,
    GoodsReceiptRead,
    MatchingToleranceCreate,
    MatchingToleranceRead,
    MatchRequest,
    MatchResponse,
    PurchaseOrderCreate,
    PurchaseOrderRead,
)
from app.services.matching.runner import run_matching_pipeline

router = APIRouter(tags=["matching"])


# -------------------------------------------------------------
# Purchase Orders
# -------------------------------------------------------------
@router.post(
    "/purchase-orders",
    response_model=PurchaseOrderRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_purchase_order(
    payload: PurchaseOrderCreate,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> PurchaseOrderRead:
    po = PurchaseOrder(
        tenant_id=auth.tenant_id,
        vendor_id=payload.vendor_id,
        po_number=payload.po_number,
        po_date=payload.po_date,
        currency=payload.currency,
        total_amount=payload.total_amount,
    )
    for line_in in payload.lines:
        po_line = PurchaseOrderLine(
            tenant_id=auth.tenant_id,
            line_number=line_in.line_number,
            item_code=line_in.item_code,
            item_description=line_in.item_description,
            hsn_code=line_in.hsn_code,
            quantity=line_in.quantity,
            unit_price=line_in.unit_price,
            taxable_amount=line_in.taxable_amount,
            tax_rate=line_in.tax_rate,
            total_amount=line_in.total_amount,
        )
        po.lines.append(po_line)

    db.add(po)
    await db.flush()
    return PurchaseOrderRead.model_validate(po)


@router.get(
    "/purchase-orders",
    response_model=list[PurchaseOrderRead],
)
async def list_purchase_orders(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> list[PurchaseOrderRead]:
    pos = (
        (
            await db.execute(
                select(PurchaseOrder)
                .where(PurchaseOrder.tenant_id == auth.tenant_id)
                .options(selectinload(PurchaseOrder.lines))
                .order_by(PurchaseOrder.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [PurchaseOrderRead.model_validate(p) for p in pos]


# -------------------------------------------------------------
# Goods Receipts
# -------------------------------------------------------------
@router.post(
    "/goods-receipts",
    response_model=GoodsReceiptRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_goods_receipt(
    payload: GoodsReceiptCreate,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> GoodsReceiptRead:
    grn = GoodsReceipt(
        tenant_id=auth.tenant_id,
        po_id=payload.po_id,
        vendor_id=payload.vendor_id,
        grn_number=payload.grn_number,
        receipt_date=payload.receipt_date,
    )
    for line_in in payload.lines:
        grn_line = GoodsReceiptLine(
            tenant_id=auth.tenant_id,
            po_line_id=line_in.po_line_id,
            line_number=line_in.line_number,
            item_code=line_in.item_code,
            item_description=line_in.item_description,
            quantity_received=line_in.quantity_received,
            quantity_accepted=line_in.quantity_accepted,
            quantity_rejected=line_in.quantity_rejected,
        )
        grn.lines.append(grn_line)

    db.add(grn)
    await db.flush()
    return GoodsReceiptRead.model_validate(grn)


@router.get(
    "/goods-receipts",
    response_model=list[GoodsReceiptRead],
)
async def list_goods_receipts(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> list[GoodsReceiptRead]:
    grns = (
        (
            await db.execute(
                select(GoodsReceipt)
                .where(GoodsReceipt.tenant_id == auth.tenant_id)
                .options(selectinload(GoodsReceipt.lines))
                .order_by(GoodsReceipt.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [GoodsReceiptRead.model_validate(g) for g in grns]


# -------------------------------------------------------------
# Matching Operations
# -------------------------------------------------------------
@router.post(
    "/invoices/{invoice_id}/match",
    response_model=MatchResponse,
)
async def match_invoice(
    invoice_id: uuid.UUID,
    payload: MatchRequest,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> MatchResponse:
    invoice = await db.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    match_rec = await run_matching_pipeline(
        session=db,
        invoice_id=invoice_id,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        po_id=payload.po_id,
        match_type=payload.match_type,
    )

    await db.refresh(invoice)
    is_matched = invoice.status == "matched"

    return MatchResponse(
        invoice_id=invoice.id,
        invoice_status=invoice.status,
        is_matched=is_matched,
        status=match_rec.status,
        match_type=match_rec.match_type,
        price_variance=match_rec.price_variance,
        quantity_variance=match_rec.quantity_variance,
        tax_variance=match_rec.tax_variance,
        total_variance=match_rec.total_variance,
        details=match_rec.details,
    )


@router.get(
    "/invoices/{invoice_id}/match-result",
    response_model=MatchResponse,
)
async def get_invoice_match_result(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> MatchResponse:
    invoice = await db.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    match_rec = (
        await db.execute(
            select(MatchRecord).where(
                MatchRecord.tenant_id == auth.tenant_id,
                MatchRecord.invoice_id == invoice_id,
            )
        )
    ).scalar_one_or_none()

    if not match_rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No match record found for this invoice")

    return MatchResponse(
        invoice_id=invoice.id,
        invoice_status=invoice.status,
        is_matched=match_rec.status == "MATCHED",
        status=match_rec.status,
        match_type=match_rec.match_type,
        price_variance=match_rec.price_variance,
        quantity_variance=match_rec.quantity_variance,
        tax_variance=match_rec.tax_variance,
        total_variance=match_rec.total_variance,
        details=match_rec.details,
    )


# -------------------------------------------------------------
# Matching Tolerances
# -------------------------------------------------------------
@router.post(
    "/matching/tolerances",
    response_model=MatchingToleranceRead,
)
async def set_matching_tolerance(
    payload: MatchingToleranceCreate,
    auth: Annotated[AuthContext, Depends(require_role("admin"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> MatchingToleranceRead:
    existing = (
        await db.execute(
            select(MatchingToleranceConfig).where(
                MatchingToleranceConfig.tenant_id == auth.tenant_id,
                MatchingToleranceConfig.vendor_id == payload.vendor_id,
            )
        )
    ).scalar_one_or_none()

    if existing:
        existing.price_tolerance_pct = payload.price_tolerance_pct
        existing.quantity_tolerance_pct = payload.quantity_tolerance_pct
        existing.amount_tolerance_abs = payload.amount_tolerance_abs
        tol = existing
    else:
        tol = MatchingToleranceConfig(
            tenant_id=auth.tenant_id,
            vendor_id=payload.vendor_id,
            price_tolerance_pct=payload.price_tolerance_pct,
            quantity_tolerance_pct=payload.quantity_tolerance_pct,
            amount_tolerance_abs=payload.amount_tolerance_abs,
        )
        db.add(tol)

    await db.flush()
    return MatchingToleranceRead.model_validate(tol)

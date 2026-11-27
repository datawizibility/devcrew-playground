import uuid
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Invoice
from app.models.matching import (
    GoodsReceipt,
    GoodsReceiptLine,
    MatchingToleranceConfig,
    MatchRecord,
    PurchaseOrder,
)
from app.services.audit import record_audit
from app.services.matching.engine import (
    ToleranceRule,
    perform_2way_match,
    perform_3way_match,
)


async def run_matching_pipeline(
    session: AsyncSession,
    invoice_id: uuid.UUID,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
    po_id: uuid.UUID | None = None,
    match_type: str = "3_WAY",
) -> MatchRecord:
    """
    Executes automated 2-Way, 3-Way, or Non-PO matching for an invoice.
    Updates invoice status to 'matched' or 'matching_failed'.
    Creates an immutable audit log entry.
    """
    invoice = await session.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != tenant_id:
        raise ValueError(f"Invoice {invoice_id} not found for tenant {tenant_id}")

    # 1. Resolve Purchase Order
    po: PurchaseOrder | None = None
    if po_id:
        po = await session.get(PurchaseOrder, po_id)
        if po and invoice.vendor_id and po.vendor_id != invoice.vendor_id:
            raise ValueError(
                f"PO vendor mismatch: Purchase Order {po.po_number} belongs to vendor {po.vendor_id}, "
                f"which does not match invoice vendor {invoice.vendor_id}."
            )
    elif invoice.raw_metadata and invoice.raw_metadata.get("po_number"):
        po_num = str(invoice.raw_metadata["po_number"]).strip()
        po = (
            await session.execute(
                select(PurchaseOrder).where(
                    PurchaseOrder.tenant_id == tenant_id,
                    PurchaseOrder.po_number == po_num,
                )
            )
        ).scalar_one_or_none()

    # 2. Handle Non-PO Invoices
    if not po:
        match_rec = MatchRecord(
            tenant_id=tenant_id,
            invoice_id=invoice.id,
            po_id=None,
            grn_id=None,
            match_type="NON_PO",
            status="MATCHED",
            price_variance=Decimal("0.00"),
            quantity_variance=Decimal("0.0000"),
            tax_variance=Decimal("0.00"),
            total_variance=Decimal("0.00"),
            details={"message": "Non-PO invoice routed directly for approval"},
        )
        # Clean previous match records
        await session.execute(
            delete(MatchRecord).where(
                MatchRecord.tenant_id == tenant_id,
                MatchRecord.invoice_id == invoice.id,
            )
        )
        session.add(match_rec)
        if invoice.status not in ("pending_approval", "approved", "posted", "rejected"):
            invoice.status = "matched"
        await session.flush()

        await record_audit(
            session=session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="invoice.matched",
            entity_type="invoice",
            entity_id=invoice.id,
            payload={"match_type": "NON_PO", "status": "MATCHED"},
        )
        return match_rec

    # 3. Resolve Tolerance Configuration (prioritize vendor-specific over tenant default)
    tol_rows = (
        (
            await session.execute(
                select(MatchingToleranceConfig)
                .where(
                    MatchingToleranceConfig.tenant_id == tenant_id,
                    (MatchingToleranceConfig.vendor_id == po.vendor_id) | (MatchingToleranceConfig.vendor_id.is_(None)),
                )
                .order_by(MatchingToleranceConfig.vendor_id.isnot(None).desc())
            )
        )
        .scalars()
        .all()
    )
    tol_row = tol_rows[0] if tol_rows else None

    tolerance = (
        ToleranceRule(
            price_tolerance_pct=tol_row.price_tolerance_pct,
            quantity_tolerance_pct=tol_row.quantity_tolerance_pct,
            amount_tolerance_abs=tol_row.amount_tolerance_abs,
        )
        if tol_row
        else ToleranceRule()
    )

    # 4. Execute Matching
    grn_id: uuid.UUID | None = None
    if match_type == "3_WAY":
        grns = (
            (
                await session.execute(
                    select(GoodsReceipt)
                    .where(
                        GoodsReceipt.tenant_id == tenant_id,
                        GoodsReceipt.po_id == po.id,
                    )
                    .options(selectinload(GoodsReceipt.lines))
                )
            )
            .scalars()
            .all()
        )

        all_grn_lines: list[GoodsReceiptLine] = []
        for g in grns:
            all_grn_lines.extend(g.lines)
            if grn_id is None:
                grn_id = g.id

        result = perform_3way_match(invoice.lines, po.lines, all_grn_lines, tolerance)
    else:
        result = perform_2way_match(invoice.lines, po.lines, tolerance)

    # 5. Persist MatchRecord and Update Invoice
    await session.execute(
        delete(MatchRecord).where(
            MatchRecord.tenant_id == tenant_id,
            MatchRecord.invoice_id == invoice.id,
        )
    )

    match_rec = MatchRecord(
        tenant_id=tenant_id,
        invoice_id=invoice.id,
        po_id=po.id,
        grn_id=grn_id,
        match_type=result.match_type,
        status=result.status,
        price_variance=result.total_price_variance,
        quantity_variance=result.total_quantity_variance,
        tax_variance=result.total_tax_variance,
        total_variance=result.total_variance_amount,
        details=result.model_dump(mode="json"),
    )
    session.add(match_rec)

    if invoice.status not in ("pending_approval", "approved", "posted", "rejected"):
        if result.is_matched:
            invoice.status = "matched"
        else:
            invoice.status = "matching_failed"

    await session.flush()

    # 6. Audit Logging
    await record_audit(
        session=session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="invoice.matched",
        entity_type="invoice",
        entity_id=invoice.id,
        payload={
            "match_type": result.match_type,
            "status": result.status,
            "is_matched": result.is_matched,
            "po_id": str(po.id),
            "grn_id": str(grn_id) if grn_id else None,
            "total_variance_amount": str(result.total_variance_amount),
        },
    )

    return match_rec

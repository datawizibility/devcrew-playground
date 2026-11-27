import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.invoice import Invoice, InvoiceLine
from app.models.template import VendorTemplate
from app.models.vendor import Vendor
from app.services.audit import record_audit
from app.services.llm.factory import get_llm_client
from app.services.storage import get_storage


async def run_extraction_pipeline(
    session: AsyncSession,
    invoice_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
) -> Invoice:
    stmt = (
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(selectinload(Invoice.documents), selectinload(Invoice.lines))
    )
    result = await session.execute(stmt)
    invoice = result.scalar_one_or_none()
    if not invoice:
        raise ValueError(f"Invoice {invoice_id} not found")

    if invoice.status in ("pending_approval", "approved", "posted", "rejected"):
        raise ValueError(f"Cannot re-extract invoice {invoice_id} currently in locked status '{invoice.status}'.")

    if invoice.is_e_invoice and invoice.status == "extracted":
        return invoice

    if not invoice.documents:
        raise ValueError(f"No document attached to invoice {invoice_id}")

    primary_doc = invoice.documents[0]
    storage = get_storage()
    doc_bytes = storage.download(primary_doc.storage_key)

    # Check for trusted template if vendor is known
    trusted_tpl = None
    if invoice.vendor_id:
        tpl_stmt = (
            select(VendorTemplate)
            .where(
                VendorTemplate.vendor_id == invoice.vendor_id,
                VendorTemplate.is_trusted.is_(True),
            )
            .limit(1)
        )
        trusted_tpl = (await session.execute(tpl_stmt)).scalar_one_or_none()

    llm = get_llm_client()
    extraction_result = await llm.extract_invoice(doc_bytes, primary_doc.file_type)
    header = extraction_result.header
    if trusted_tpl:
        extraction_result.extraction_method = "template_cache"
        # Only boost confidence if required fields are present; never force 1.0 blindly
        if (
            extraction_result.overall_confidence >= 0.70
            and header.invoice_number.value
            and header.total_amount.value is not None
        ):
            extraction_result.overall_confidence = min(0.99, extraction_result.overall_confidence + 0.10)
        # Apply field rules configured on trusted template
        if trusted_tpl.field_rules:
            for field_name, rule_val in trusted_tpl.field_rules.items():
                if hasattr(header, field_name):
                    fld = getattr(header, field_name)
                    if hasattr(fld, "value") and fld.value is None:
                        fld.value = rule_val

    # Associate Vendor if GSTIN or name available
    if not invoice.vendor_id and header.vendor_gstin.value:
        v_stmt = select(Vendor).where(Vendor.gstin == header.vendor_gstin.value).limit(1)
        vendor = (await session.execute(v_stmt)).scalar_one_or_none()
        if not vendor and header.vendor_name.value:
            vendor = Vendor(
                tenant_id=invoice.tenant_id,
                legal_name=header.vendor_name.value,
                gstin=header.vendor_gstin.value,
            )
            session.add(vendor)
            await session.flush()
        if vendor:
            invoice.vendor_id = vendor.id

    # Populate header values
    if header.invoice_number.value:
        invoice.invoice_number = header.invoice_number.value
    if header.invoice_date.value:
        invoice.invoice_date = header.invoice_date.value
    if header.total_amount.value is not None:
        invoice.total_amount = header.total_amount.value
    if header.taxable_amount.value is not None:
        invoice.taxable_amount = header.taxable_amount.value
    if header.tax_amount.value is not None:
        invoice.tax_amount = header.tax_amount.value

    invoice.raw_metadata = extraction_result.model_dump(mode="json")

    # Populate lines via relationship
    new_lines = []
    for item in extraction_result.lines:
        line = InvoiceLine(
            tenant_id=invoice.tenant_id,
            invoice_id=invoice.id,
            line_number=item.line_number,
            item_description=item.description.value,
            hsn_code=item.hsn_code.value,
            quantity=item.quantity.value,
            unit_price=item.unit_price.value,
            taxable_amount=item.taxable_amount.value,
            tax_rate=item.tax_rate.value,
            cgst_amount=item.cgst_amount.value,
            sgst_amount=item.sgst_amount.value,
            igst_amount=item.igst_amount.value,
            total_amount=item.total_amount.value,
        )
        new_lines.append(line)
    invoice.lines = new_lines

    # Route status
    if extraction_result.is_low_confidence(threshold=0.85):
        invoice.status = "needs_review"
    else:
        invoice.status = "extracted"

    await session.flush()

    # Record audit event
    await record_audit(
        session,
        tenant_id=invoice.tenant_id,
        actor_user_id=actor_user_id,
        action="invoice.extracted",
        entity_type="invoice",
        entity_id=invoice.id,
        payload={
            "overall_confidence": extraction_result.overall_confidence,
            "status": invoice.status,
            "method": extraction_result.extraction_method,
            "lines_count": len(extraction_result.lines),
        },
    )

    return invoice

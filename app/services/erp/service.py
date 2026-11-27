import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Invoice, Vendor
from app.models.compliance import ComplianceResult
from app.models.erp import ErpConfig, ErpPosting
from app.services.audit import record_audit
from app.services.erp.adapters import get_erp_adapter


async def post_invoice_to_erp(
    session: AsyncSession,
    invoice_id: uuid.UUID,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
    erp_config_id: uuid.UUID | None = None,
) -> ErpPosting:
    """
    Executes ERP journal posting for an approved AP invoice.
    Updates invoice status to 'posted' and writes an immutable audit record.
    """
    invoice = await session.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != tenant_id:
        raise ValueError(f"Invoice {invoice_id} not found for tenant {tenant_id}")

    if invoice.status != "approved":
        raise ValueError(
            f"Invoice {invoice_id} must be in 'approved' status to post to ERP (current status: {invoice.status})"
        )

    # Check if invoice has already been successfully posted to ERP
    existing_posting = (
        await session.execute(
            select(ErpPosting).where(
                ErpPosting.tenant_id == tenant_id,
                ErpPosting.invoice_id == invoice.id,
                ErpPosting.status == "SUCCESS",
            )
        )
    ).scalar_one_or_none()
    if existing_posting:
        raise ValueError(
            f"Invoice {invoice_id} has already been posted to ERP (ERP Reference: {existing_posting.erp_reference})"
        )

    # 1. Load Vendor & Compliance Data
    vendor = await session.get(Vendor, invoice.vendor_id) if invoice.vendor_id else None

    compliance_results = (
        (
            await session.execute(
                select(ComplianceResult).where(
                    ComplianceResult.tenant_id == tenant_id,
                    ComplianceResult.invoice_id == invoice.id,
                )
            )
        )
        .scalars()
        .all()
    )

    # 2. Resolve ERP Configuration
    config: ErpConfig | None = None
    if erp_config_id:
        config = await session.get(ErpConfig, erp_config_id)
        if config and config.tenant_id != tenant_id:
            raise ValueError(f"ERP configuration {erp_config_id} does not belong to tenant {tenant_id}.")

    if not config:
        config = (
            await session.execute(
                select(ErpConfig)
                .where(ErpConfig.tenant_id == tenant_id, ErpConfig.is_active.is_(True))
                .order_by(ErpConfig.created_at.desc())
            )
        ).scalar_one_or_none()

    if not config:
        config = ErpConfig(
            tenant_id=tenant_id,
            erp_type="GENERIC_JSON",
            adapter_name="Default Generic JSON Adapter",
            is_active=True,
            settings={},
        )
        session.add(config)
        await session.flush()

    # 3. Execute Posting via Adapter
    adapter = get_erp_adapter(config.erp_type)
    res = await adapter.post_invoice(
        invoice=invoice,
        vendor=vendor,  # type: ignore
        config=config,
        compliance_results=compliance_results,
    )

    now = dt.datetime.now(dt.UTC)
    posting = ErpPosting(
        tenant_id=tenant_id,
        invoice_id=invoice.id,
        erp_config_id=config.id,
        status="SUCCESS" if res.success else "FAILED",
        erp_reference=res.erp_reference,
        payload=res.payload,
        response=res.response,
        error_message=res.error_message,
        posted_at=now if res.success else None,
    )
    session.add(posting)

    if res.success:
        invoice.status = "posted"

        await record_audit(
            session=session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="invoice.posted_to_erp",
            entity_type="invoice",
            entity_id=invoice.id,
            payload={
                "erp_type": config.erp_type,
                "erp_reference": res.erp_reference,
                "total_amount": str(invoice.total_amount),
            },
        )
    else:
        await record_audit(
            session=session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="invoice.erp_posting_failed",
            entity_type="invoice",
            entity_id=invoice.id,
            payload={
                "erp_type": config.erp_type,
                "error": res.error_message,
            },
        )

    await session.flush()
    return posting

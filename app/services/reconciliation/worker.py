import datetime
import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Invoice, Vendor
from app.services.audit import record_audit
from app.services.compliance.msme import evaluate_msme_status
from app.services.reconciliation.engine import run_gstr2b_reconciliation


class MsmeEscalationAlert(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    invoice_number: str
    vendor_name: str
    days_remaining: int
    total_amount: Decimal = Field(default=Decimal("0.00"))
    status: str  # BREACHED, WARNING
    message: str


class MsmeEscalationReport(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    as_of_date: datetime.date
    total_scanned: int = 0
    breached_count: int = 0
    warning_count: int = 0
    alerts: list[MsmeEscalationAlert] = Field(default_factory=list)


async def scan_msme_escalations(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    as_of_date: datetime.date | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> MsmeEscalationReport:
    """
    Scans pending invoices for Micro and Small enterprises to detect payment deadline breaches
    or impending 7-day deadlines under Section 43B(h).
    """
    if as_of_date is None:
        as_of_date = datetime.date.today()

    stmt = (
        select(Invoice, Vendor)
        .join(Vendor, Invoice.vendor_id == Vendor.id)
        .where(
            Invoice.tenant_id == tenant_id,
            Invoice.status != "rejected",
            Invoice.status != "posted",  # Already posted/paid invoices are settled
            (Vendor.is_msme.is_(True) | Vendor.udyam_number.isnot(None)),
        )
    )
    rows = (await session.execute(stmt)).all()

    total_scanned = len(rows)
    breached_count = 0
    warning_count = 0
    alerts: list[MsmeEscalationAlert] = []

    for inv, vendor in rows:
        inv_date = inv.invoice_date or as_of_date
        meta = inv.raw_metadata or {}
        has_agr = meta.get("has_written_agreement", False)
        agr_days = meta.get("agreement_days", 45)
        msme_status = evaluate_msme_status(
            invoice_date=inv_date,
            as_of_date=as_of_date,
            has_written_agreement=bool(has_agr),
            agreement_days=int(agr_days),
        )

        if msme_status.is_breached:
            breached_count += 1
            alerts.append(
                MsmeEscalationAlert(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number or "UNASSIGNED",
                    vendor_name=vendor.legal_name,
                    days_remaining=msme_status.days_remaining,
                    total_amount=inv.total_amount or Decimal("0.00"),
                    status="BREACHED",
                    message=msme_status.message,
                )
            )
        elif msme_status.is_warning:
            warning_count += 1
            alerts.append(
                MsmeEscalationAlert(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number or "UNASSIGNED",
                    vendor_name=vendor.legal_name,
                    days_remaining=msme_status.days_remaining,
                    total_amount=inv.total_amount or Decimal("0.00"),
                    status="WARNING",
                    message=msme_status.message,
                )
            )

    report = MsmeEscalationReport(
        as_of_date=as_of_date,
        total_scanned=total_scanned,
        breached_count=breached_count,
        warning_count=warning_count,
        alerts=alerts,
    )

    if alerts:
        await record_audit(
            session=session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="msme.escalation_scanned",
            entity_type="msme_escalation",
            entity_id=None,
            payload={
                "as_of_date": as_of_date.isoformat(),
                "total_scanned": total_scanned,
                "breached_count": breached_count,
                "warning_count": warning_count,
            },
        )

    return report


async def run_nightly_ops_batch(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    filing_period: str | None = None,
    as_of_date: datetime.date | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """
    Consolidated nightly operational pipeline execution.
    1. Reconciles GSTR-2B ITC against internal purchase invoices.
    2. Runs MSME 43B(h) escalation check.
    """
    reconciled_records = await run_gstr2b_reconciliation(
        session=session,
        tenant_id=tenant_id,
        filing_period=filing_period,
        actor_user_id=actor_user_id,
    )

    msme_report = await scan_msme_escalations(
        session=session,
        tenant_id=tenant_id,
        as_of_date=as_of_date,
        actor_user_id=actor_user_id,
    )

    return {
        "reconciliation": {
            "total_reconciled": len(reconciled_records),
            "exact_matches": sum(1 for r in reconciled_records if r.match_status == "EXACT_MATCH"),
            "amount_mismatches": sum(1 for r in reconciled_records if r.match_status == "AMOUNT_MISMATCH"),
            "missing_in_gstr2b": sum(1 for r in reconciled_records if r.match_status == "MISSING_IN_GSTR2B"),
            "missing_in_books": sum(1 for r in reconciled_records if r.match_status == "MISSING_IN_BOOKS"),
        },
        "msme_escalation": {
            "total_scanned": msme_report.total_scanned,
            "breached_count": msme_report.breached_count,
            "warning_count": msme_report.warning_count,
            "alerts_count": len(msme_report.alerts),
        },
    }

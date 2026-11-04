import datetime
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Invoice, Vendor
from app.models.compliance import ComplianceResult
from app.schemas.analytics import (
    AgingBucket,
    ApAgingSummary,
    ApQueueOverview,
    ItcAtRiskSummary,
    MsmeCountdownSummary,
    StatusMetric,
    StatutoryComplianceAnalytics,
    TdsSectionSummary,
    TouchlessRate,
)
from app.services.compliance.msme import evaluate_msme_status

KNOWN_STATUSES = [
    "intake",
    "needs_review",
    "extracted",
    "compliance_failed",
    "compliance_passed",
    "matching_failed",
    "matched",
    "pending_approval",
    "approved",
    "posted",
    "rejected",
]


async def get_ap_queue_overview(session: AsyncSession, tenant_id: uuid.UUID) -> ApQueueOverview:
    """Calculates real-time invoice queue metrics, counts, amounts, and touchless processing rate."""
    # Query all invoices for this tenant
    stmt = select(Invoice).where(Invoice.tenant_id == tenant_id)
    invoices = (await session.execute(stmt)).scalars().all()

    total_invoices = len(invoices)
    total_payable = Decimal("0.00")
    touchless_count = 0

    by_status: dict[str, StatusMetric] = {
        s: StatusMetric(status=s, count=0, total_amount=Decimal("0.00")) for s in KNOWN_STATUSES
    }

    for inv in invoices:
        amt = inv.total_amount or Decimal("0.00")
        if inv.status != "rejected":
            total_payable += amt

        if inv.status in by_status:
            by_status[inv.status].count += 1
            by_status[inv.status].total_amount += amt
        else:
            by_status[inv.status] = StatusMetric(status=inv.status, count=1, total_amount=amt)

        # Check touchless criteria (e-invoice or template matched)
        meta = inv.raw_metadata or {}
        if inv.is_e_invoice or meta.get("template_matched") is True or meta.get("touchless") is True:
            touchless_count += 1

    rate_pct = Decimal(round((touchless_count / total_invoices) * 100, 2)) if total_invoices > 0 else Decimal("0.00")

    return ApQueueOverview(
        total_invoices=total_invoices,
        total_payable_amount=total_payable,
        by_status=by_status,
        touchless=TouchlessRate(
            total_invoices=total_invoices,
            touchless_invoices=touchless_count,
            touchless_rate_pct=rate_pct,
        ),
    )


async def get_ap_aging_summary(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    as_of_date: datetime.date | None = None,
) -> ApAgingSummary:
    """Calculates 5-tier financial aging summary for outstanding payables."""
    if as_of_date is None:
        as_of_date = datetime.date.today()

    stmt = select(Invoice).where(
        Invoice.tenant_id == tenant_id,
        Invoice.status != "rejected",
        Invoice.invoice_date.isnot(None),
    )
    invoices = (await session.execute(stmt)).scalars().all()

    bucket_defs = [
        ("0_15_days", 0, 15),
        ("16_30_days", 16, 30),
        ("31_45_days", 31, 45),
        ("46_60_days", 46, 60),
        ("over_60_days", 61, None),
    ]

    buckets = {
        name: AgingBucket(bucket_name=name, min_days=min_d, max_days=max_d, count=0, total_amount=Decimal("0.00"))
        for name, min_d, max_d in bucket_defs
    }

    total_count = 0
    total_amount = Decimal("0.00")

    for inv in invoices:
        inv_date = inv.invoice_date or as_of_date
        days = (as_of_date - inv_date).days
        amt = inv.total_amount or Decimal("0.00")

        total_count += 1
        total_amount += amt

        if days <= 15:
            buckets["0_15_days"].count += 1
            buckets["0_15_days"].total_amount += amt
        elif 16 <= days <= 30:
            buckets["16_30_days"].count += 1
            buckets["16_30_days"].total_amount += amt
        elif 31 <= days <= 45:
            buckets["31_45_days"].count += 1
            buckets["31_45_days"].total_amount += amt
        elif 46 <= days <= 60:
            buckets["46_60_days"].count += 1
            buckets["46_60_days"].total_amount += amt
        else:
            buckets["over_60_days"].count += 1
            buckets["over_60_days"].total_amount += amt

    return ApAgingSummary(
        as_of_date=as_of_date,
        buckets=buckets,
        total_count=total_count,
        total_amount=total_amount,
    )


async def get_statutory_compliance_analytics(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    as_of_date: datetime.date | None = None,
) -> StatutoryComplianceAnalytics:
    """Calculates MSME Section 43B(h) countdowns, ITC at risk, and TDS withholding totals."""
    if as_of_date is None:
        as_of_date = datetime.date.today()

    # 1. MSME Countdown
    msme_stmt = (
        select(Invoice, Vendor)
        .join(Vendor, Invoice.vendor_id == Vendor.id)
        .where(
            Invoice.tenant_id == tenant_id,
            Invoice.status != "rejected",
            (Vendor.is_msme.is_(True) | Vendor.udyam_number.isnot(None)),
        )
    )
    msme_rows = (await session.execute(msme_stmt)).all()

    msme_summary = MsmeCountdownSummary()
    for inv, _vendor in msme_rows:
        inv_date = inv.invoice_date or as_of_date
        amt = inv.total_amount or Decimal("0.00")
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
            msme_summary.breached_count += 1
            msme_summary.breached_amount += amt
        elif msme_status.is_warning:
            msme_summary.warning_count += 1
            msme_summary.warning_amount += amt
        else:
            msme_summary.safe_count += 1
            msme_summary.safe_amount += amt

        msme_summary.total_msme_liability += amt

    # 2. ITC at Risk (Compliance Failed Invoices)
    fail_stmt = select(Invoice).where(
        Invoice.tenant_id == tenant_id,
        Invoice.status == "compliance_failed",
    )
    fail_invoices = (await session.execute(fail_stmt)).scalars().all()

    itc_summary = ItcAtRiskSummary(at_risk_invoices_count=len(fail_invoices))
    for inv in fail_invoices:
        if inv.lines:
            cgst = sum((line.cgst_amount or Decimal("0.00")) for line in inv.lines)
            sgst = sum((line.sgst_amount or Decimal("0.00")) for line in inv.lines)
            igst = sum((line.igst_amount or Decimal("0.00")) for line in inv.lines)
        else:
            # Fallback to tax_amount if lines not parsed
            cgst = Decimal("0.00")
            sgst = Decimal("0.00")
            igst = inv.tax_amount or Decimal("0.00")

        itc_summary.cgst_at_risk += cgst
        itc_summary.sgst_at_risk += sgst
        itc_summary.igst_at_risk += igst

    itc_summary.total_itc_at_risk = itc_summary.cgst_at_risk + itc_summary.sgst_at_risk + itc_summary.igst_at_risk

    # 3. TDS Quarterly Summary
    tds_stmt = select(ComplianceResult).where(
        ComplianceResult.tenant_id == tenant_id,
        ComplianceResult.check_code == "TDS_APPLICABILITY",
    )
    tds_results = (await session.execute(tds_stmt)).scalars().all()

    tds_groups: dict[str, dict[str, Any]] = {}
    for r in tds_results:
        ev = r.evidence or {}
        sec = ev.get("section_code", "194C")
        amt_str = ev.get("tds_amount", "0.00")
        try:
            amt = Decimal(str(amt_str))
        except Exception:
            amt = Decimal("0.00")

        if sec not in tds_groups:
            tds_groups[sec] = {"total_withheld": Decimal("0.00"), "invoice_ids": set()}
        tds_groups[sec]["total_withheld"] += amt
        tds_groups[sec]["invoice_ids"].add(r.invoice_id)

    tds_quarterly = [
        TdsSectionSummary(
            section_code=sec,
            total_withheld=data["total_withheld"],
            invoices_count=len(data["invoice_ids"]),
        )
        for sec, data in sorted(tds_groups.items())
    ]

    return StatutoryComplianceAnalytics(
        as_of_date=as_of_date,
        msme_countdown=msme_summary,
        itc_at_risk=itc_summary,
        tds_quarterly=tds_quarterly,
    )

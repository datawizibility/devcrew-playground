import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.models.reconciliation import Gstr2bEntry, ReconciliationRecord
from app.schemas.reconciliation import (
    Gstr2bUploadRequest,
    Gstr2bUploadResponse,
    ReconciliationRecordRead,
    ReconciliationRunRequest,
    ReconciliationSummary,
)
from app.services.reconciliation.engine import (
    parse_gstr2b_json,
    run_gstr2b_reconciliation,
)
from app.services.reconciliation.worker import (
    MsmeEscalationReport,
    scan_msme_escalations,
)

router = APIRouter(tags=["reconciliation"])


@router.post(
    "/reconciliation/gstr2b/upload",
    response_model=Gstr2bUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_gstr2b(
    payload: Gstr2bUploadRequest,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> Gstr2bUploadResponse:
    """Ingests GSTR-2B statement data from GSTN or GSP portal."""
    parsed_entries = parse_gstr2b_json(payload.data)

    models: list[Gstr2bEntry] = []
    for item in parsed_entries:
        entry = Gstr2bEntry(
            tenant_id=auth.tenant_id,
            supplier_gstin=item["supplier_gstin"],
            supplier_name=item.get("supplier_name"),
            invoice_number=item["invoice_number"],
            invoice_date=item["invoice_date"],
            invoice_type=item.get("invoice_type", "R"),
            total_amount=item.get("total_amount", Decimal("0.00")),
            taxable_amount=item.get("taxable_amount", Decimal("0.00")),
            cgst_amount=item.get("cgst_amount", Decimal("0.00")),
            sgst_amount=item.get("sgst_amount", Decimal("0.00")),
            igst_amount=item.get("igst_amount", Decimal("0.00")),
            itc_available=item.get("itc_available", True),
            filing_period=payload.filing_period,
            raw_data=item.get("raw_data", {}),
        )
        models.append(entry)

    db.add_all(models)
    await db.flush()

    return Gstr2bUploadResponse(
        filing_period=payload.filing_period,
        entries_created=len(models),
    )


def _build_summary(records: list[ReconciliationRecord], filing_period: str | None = None) -> ReconciliationSummary:
    exact = 0
    mismatch = 0
    missing_2b = 0
    missing_books = 0
    eligible_tax = Decimal("0.00")
    at_risk_tax = Decimal("0.00")

    reads: list[ReconciliationRecordRead] = []
    for r in records:
        reads.append(ReconciliationRecordRead.model_validate(r))
        tax_str = (r.details or {}).get("tax_amount")
        if tax_str:
            try:
                tax_val = Decimal(str(tax_str))
            except Exception:
                tax_val = Decimal("0.00")
        else:
            tax_val = r.tax_difference

        if r.match_status == "EXACT_MATCH":
            exact += 1
            if r.itc_eligible:
                eligible_tax += tax_val
            else:
                at_risk_tax += tax_val
        elif r.match_status == "AMOUNT_MISMATCH":
            mismatch += 1
            at_risk_tax += tax_val
        elif r.match_status == "MISSING_IN_GSTR2B":
            missing_2b += 1
            at_risk_tax += tax_val
        elif r.match_status == "MISSING_IN_BOOKS":
            missing_books += 1
            at_risk_tax += tax_val

    return ReconciliationSummary(
        filing_period=filing_period,
        total_records=len(records),
        exact_matches=exact,
        amount_mismatches=mismatch,
        missing_in_gstr2b=missing_2b,
        missing_in_books=missing_books,
        itc_eligible_tax=eligible_tax,
        itc_at_risk_tax=at_risk_tax,
        records=reads,
    )


@router.post("/reconciliation/run", response_model=ReconciliationSummary)
async def run_reconciliation(
    payload: ReconciliationRunRequest,
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ReconciliationSummary:
    """Executes automated reconciliation between internal AP purchase invoices and GSTR-2B statement."""
    records = await run_gstr2b_reconciliation(
        session=db,
        tenant_id=auth.tenant_id,
        filing_period=payload.filing_period,
        actor_user_id=auth.user_id,
    )
    return _build_summary(records, filing_period=payload.filing_period)


@router.get("/reconciliation/summary", response_model=ReconciliationSummary)
async def get_reconciliation_summary(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
    filing_period: Annotated[str | None, Query()] = None,
) -> ReconciliationSummary:
    """Retrieves current GSTR-2B reconciliation summary and ITC risk metrics."""
    stmt = select(ReconciliationRecord).where(ReconciliationRecord.tenant_id == auth.tenant_id)
    if filing_period:
        stmt = stmt.where(ReconciliationRecord.filing_period == filing_period)
    records = (await db.execute(stmt)).scalars().all()
    return _build_summary(records, filing_period=filing_period)


@router.post("/reconciliation/msme-escalate", response_model=MsmeEscalationReport)
async def trigger_msme_escalation(
    auth: Annotated[AuthContext, Depends(require_role("admin", "ap_team", "finance_lead"))],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
    as_of_date: Annotated[datetime.date | None, Query()] = None,
) -> MsmeEscalationReport:
    """Executes MSME Section 43B(h) payment deadline escalation scan."""
    return await scan_msme_escalations(
        session=db,
        tenant_id=auth.tenant_id,
        as_of_date=as_of_date,
        actor_user_id=auth.user_id,
    )

import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_current_user, get_tenant_db
from app.schemas.analytics import (
    ApAgingSummary,
    ApQueueOverview,
    StatutoryComplianceAnalytics,
)
from app.services.analytics import (
    get_ap_aging_summary,
    get_ap_queue_overview,
    get_statutory_compliance_analytics,
)

router = APIRouter(tags=["analytics"])


@router.get("/analytics/overview", response_model=ApQueueOverview)
async def get_overview(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
) -> ApQueueOverview:
    """Returns real-time operational AP queue counts, liabilities, and touchless rate."""
    return await get_ap_queue_overview(db, auth.tenant_id)


@router.get("/analytics/aging", response_model=ApAgingSummary)
async def get_aging(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
    as_of_date: Annotated[datetime.date | None, Query()] = None,
) -> ApAgingSummary:
    """Returns 5-tier financial aging summary (0-15, 16-30, 31-45, 46-60, over 60 days)."""
    return await get_ap_aging_summary(db, auth.tenant_id, as_of_date=as_of_date)


@router.get("/analytics/compliance", response_model=StatutoryComplianceAnalytics)
async def get_compliance(
    auth: Annotated[AuthContext, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_tenant_db)],
    as_of_date: Annotated[datetime.date | None, Query()] = None,
) -> StatutoryComplianceAnalytics:
    """Returns Indian statutory compliance analytics: MSME 43B(h) countdowns, ITC at risk, and TDS totals."""
    return await get_statutory_compliance_analytics(db, auth.tenant_id, as_of_date=as_of_date)

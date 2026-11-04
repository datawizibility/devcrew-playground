import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StatusMetric(BaseModel):
    status: str
    count: int = 0
    total_amount: Decimal = Field(default=Decimal("0.00"))


class TouchlessRate(BaseModel):
    total_invoices: int = 0
    touchless_invoices: int = 0
    touchless_rate_pct: Decimal = Field(default=Decimal("0.00"))


class ApQueueOverview(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total_invoices: int = 0
    total_payable_amount: Decimal = Field(default=Decimal("0.00"))
    by_status: dict[str, StatusMetric] = Field(default_factory=dict)
    touchless: TouchlessRate = Field(default_factory=TouchlessRate)


class AgingBucket(BaseModel):
    bucket_name: str
    min_days: int
    max_days: int | None = None
    count: int = 0
    total_amount: Decimal = Field(default=Decimal("0.00"))


class ApAgingSummary(BaseModel):
    as_of_date: datetime.date
    buckets: dict[str, AgingBucket] = Field(default_factory=dict)
    total_count: int = 0
    total_amount: Decimal = Field(default=Decimal("0.00"))


class MsmeCountdownSummary(BaseModel):
    breached_count: int = 0
    breached_amount: Decimal = Field(default=Decimal("0.00"))
    warning_count: int = 0
    warning_amount: Decimal = Field(default=Decimal("0.00"))
    safe_count: int = 0
    safe_amount: Decimal = Field(default=Decimal("0.00"))
    total_msme_liability: Decimal = Field(default=Decimal("0.00"))


class ItcAtRiskSummary(BaseModel):
    at_risk_invoices_count: int = 0
    cgst_at_risk: Decimal = Field(default=Decimal("0.00"))
    sgst_at_risk: Decimal = Field(default=Decimal("0.00"))
    igst_at_risk: Decimal = Field(default=Decimal("0.00"))
    total_itc_at_risk: Decimal = Field(default=Decimal("0.00"))


class TdsSectionSummary(BaseModel):
    section_code: str
    total_withheld: Decimal = Field(default=Decimal("0.00"))
    invoices_count: int = 0


class StatutoryComplianceAnalytics(BaseModel):
    as_of_date: datetime.date
    msme_countdown: MsmeCountdownSummary = Field(default_factory=MsmeCountdownSummary)
    itc_at_risk: ItcAtRiskSummary = Field(default_factory=ItcAtRiskSummary)
    tds_quarterly: list[TdsSectionSummary] = Field(default_factory=list)

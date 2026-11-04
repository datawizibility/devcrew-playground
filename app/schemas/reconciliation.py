import datetime
import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Gstr2bUploadRequest(BaseModel):
    filing_period: str | None = None
    data: dict[str, Any]


class Gstr2bUploadResponse(BaseModel):
    filing_period: str | None = None
    entries_created: int


class ReconciliationRunRequest(BaseModel):
    filing_period: str | None = None


class ReconciliationRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID | None = None
    gstr2b_entry_id: uuid.UUID | None = None
    match_status: str
    tax_difference: Decimal = Field(default=Decimal("0.00"))
    itc_eligible: bool
    filing_period: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    reconciled_at: datetime.datetime


class ReconciliationSummary(BaseModel):
    filing_period: str | None = None
    total_records: int = 0
    exact_matches: int = 0
    amount_mismatches: int = 0
    missing_in_gstr2b: int = 0
    missing_in_books: int = 0
    itc_eligible_tax: Decimal = Field(default=Decimal("0.00"))
    itc_at_risk_tax: Decimal = Field(default=Decimal("0.00"))
    records: list[ReconciliationRecordRead] = Field(default_factory=list)

import datetime
import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict


class ErpConfigCreate(BaseModel):
    erp_type: str = "GENERIC_JSON"  # GENERIC_JSON, GENERIC_CSV, TALLY_PRIME, SAP_B1
    adapter_name: str = "Default ERP Adapter"
    is_active: bool = True
    settings: dict[str, Any] = {}


class ErpConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    erp_type: str
    adapter_name: str
    is_active: bool
    settings: dict[str, Any]
    created_at: datetime.datetime


class JournalEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ledger_name: str
    entry_type: str
    amount: Decimal


class JournalVoucherPreview(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    voucher_date: datetime.date
    reference_number: str
    vendor_name: str
    total_debit: Decimal
    total_credit: Decimal
    is_balanced: bool
    entries: list[JournalEntryRead]


class ErpPostingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    erp_config_id: uuid.UUID | None
    status: str
    erp_reference: str | None
    payload: dict[str, Any]
    response: dict[str, Any]
    error_message: str | None
    posted_at: datetime.datetime | None
    created_at: datetime.datetime

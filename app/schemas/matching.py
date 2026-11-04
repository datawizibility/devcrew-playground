import datetime
import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict


class PurchaseOrderLineCreate(BaseModel):
    line_number: int
    item_code: str | None = None
    item_description: str
    hsn_code: str | None = None
    quantity: Decimal
    unit_price: Decimal
    taxable_amount: Decimal
    tax_rate: Decimal | None = None
    total_amount: Decimal


class PurchaseOrderLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_number: int
    item_code: str | None
    item_description: str
    hsn_code: str | None
    quantity: Decimal
    unit_price: Decimal
    taxable_amount: Decimal
    tax_rate: Decimal | None
    total_amount: Decimal


class PurchaseOrderCreate(BaseModel):
    vendor_id: uuid.UUID
    po_number: str
    po_date: datetime.date
    currency: str = "INR"
    total_amount: Decimal
    lines: list[PurchaseOrderLineCreate]


class PurchaseOrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vendor_id: uuid.UUID
    po_number: str
    po_date: datetime.date
    status: str
    currency: str
    total_amount: Decimal
    lines: list[PurchaseOrderLineRead]
    created_at: datetime.datetime


class GoodsReceiptLineCreate(BaseModel):
    po_line_id: uuid.UUID | None = None
    line_number: int
    item_code: str | None = None
    item_description: str
    quantity_received: Decimal
    quantity_accepted: Decimal
    quantity_rejected: Decimal = Decimal("0.0000")


class GoodsReceiptLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    po_line_id: uuid.UUID | None
    line_number: int
    item_code: str | None
    item_description: str
    quantity_received: Decimal
    quantity_accepted: Decimal
    quantity_rejected: Decimal


class GoodsReceiptCreate(BaseModel):
    po_id: uuid.UUID
    vendor_id: uuid.UUID
    grn_number: str
    receipt_date: datetime.date
    lines: list[GoodsReceiptLineCreate]


class GoodsReceiptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    po_id: uuid.UUID
    vendor_id: uuid.UUID
    grn_number: str
    receipt_date: datetime.date
    status: str
    lines: list[GoodsReceiptLineRead]
    created_at: datetime.datetime


class MatchRequest(BaseModel):
    po_id: uuid.UUID | None = None
    match_type: str = "3_WAY"  # 2_WAY, 3_WAY


class MatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    invoice_status: str
    is_matched: bool
    status: str
    match_type: str
    price_variance: Decimal
    quantity_variance: Decimal
    tax_variance: Decimal
    total_variance: Decimal
    details: dict[str, Any]


class MatchingToleranceCreate(BaseModel):
    vendor_id: uuid.UUID | None = None
    price_tolerance_pct: Decimal = Decimal("2.00")
    quantity_tolerance_pct: Decimal = Decimal("0.00")
    amount_tolerance_abs: Decimal = Decimal("50.00")


class MatchingToleranceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vendor_id: uuid.UUID | None
    price_tolerance_pct: Decimal
    quantity_tolerance_pct: Decimal
    amount_tolerance_abs: Decimal
    created_at: datetime.datetime

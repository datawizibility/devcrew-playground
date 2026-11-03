import datetime
import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel


class DocumentOut(BaseModel):
    id: uuid.UUID
    file_name: str
    file_type: str
    file_size_bytes: int
    content_hash: str
    created_at: datetime.datetime

    model_config = {"from_attributes": True}


class InvoiceLineOut(BaseModel):
    id: uuid.UUID
    line_number: int
    item_description: str
    hsn_code: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    taxable_amount: Decimal | None = None
    tax_rate: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    total_amount: Decimal | None = None

    model_config = {"from_attributes": True}


class InvoiceOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    invoice_number: str | None = None
    invoice_date: datetime.date | None = None
    vendor_id: uuid.UUID | None = None
    status: str
    intake_source: str
    is_e_invoice: bool
    irn: str | None = None
    currency: str
    total_amount: Decimal | None = None
    taxable_amount: Decimal | None = None
    tax_amount: Decimal | None = None
    created_at: datetime.datetime
    documents: list[DocumentOut] = []
    lines: list[InvoiceLineOut] = []

    model_config = {"from_attributes": True}


class InvoiceIntakeResponse(BaseModel):
    invoice_id: uuid.UUID
    document_id: uuid.UUID
    status: str
    is_e_invoice: bool
    message: str

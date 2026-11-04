import datetime
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import TenantMixin


class Gstr2bEntry(TenantMixin):
    __tablename__ = "gstr2b_entries"

    supplier_gstin: Mapped[str] = mapped_column(String(15), nullable=False, index=True)
    supplier_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    invoice_number: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    invoice_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    invoice_type: Mapped[str] = mapped_column(String(20), nullable=False, default="R")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
    igst_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
    itc_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    filing_period: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    raw_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ReconciliationRecord(TenantMixin):
    __tablename__ = "reconciliation_records"

    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    gstr2b_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gstr2b_entries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    match_status: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True
    )  # EXACT_MATCH, AMOUNT_MISMATCH, DATE_MISMATCH, MISSING_IN_GSTR2B, MISSING_IN_BOOKS
    tax_difference: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
    itc_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    filing_period: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    reconciled_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.datetime.now(datetime.UTC)
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    invoice: Mapped["Invoice | None"] = relationship("Invoice", lazy="selectin")  # type: ignore
    gstr2b_entry: Mapped["Gstr2bEntry | None"] = relationship("Gstr2bEntry", lazy="selectin")

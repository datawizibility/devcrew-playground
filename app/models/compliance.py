import datetime
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import TenantMixin


class ComplianceResult(TenantMixin):
    __tablename__ = "compliance_results"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    check_code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PASS")  # PASS, FAIL, WARN, SKIPPED
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="BLOCK")  # BLOCK, WARN, INFO
    message: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="compliance_results")  # type: ignore


class TdsRateTable(TenantMixin):
    __tablename__ = "tds_rates"

    section_code: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    new_section_code_2025: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nature_of_payment: Mapped[str] = mapped_column(String(100), nullable=False)
    rate_individual: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    rate_company: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    threshold_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
    effective_from: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ValidationRuleConfig(TenantMixin):
    __tablename__ = "validation_rule_configs"

    rule_code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    rule_name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="BLOCK")  # BLOCK, WARN
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

import datetime
import uuid
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import TenantMixin


class VendorTemplate(TenantMixin):
    __tablename__ = "vendor_templates"

    vendor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    template_name: Mapped[str] = mapped_column(String(255), nullable=False, default="Default Layout")
    layout_signature: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    sample_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    confirmation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_trusted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    field_rules: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

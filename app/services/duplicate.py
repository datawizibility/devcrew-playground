import hashlib
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.invoice import Invoice


def compute_content_hash(content: bytes) -> str:
    """Compute SHA-256 hash hex digest of bytes."""
    return hashlib.sha256(content).hexdigest()


async def check_content_duplicate(session: AsyncSession, content_hash: str) -> Document | None:
    """Check if a document with this content_hash already exists within tenant (RLS-scoped)."""
    stmt = select(Document).where(Document.content_hash == content_hash).limit(1)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def check_metadata_duplicate(
    session: AsyncSession,
    *,
    invoice_number: str | None = None,
    total_amount: Decimal | None = None,
    vendor_id: uuid.UUID | None = None,
) -> Invoice | None:
    """Check if an active invoice with matching metadata already exists within tenant."""
    if not invoice_number:
        return None

    stmt = select(Invoice).where(
        Invoice.invoice_number == invoice_number,
        Invoice.status != "void",
    )
    if total_amount is not None:
        stmt = stmt.where(Invoice.total_amount == total_amount)
    if vendor_id is not None:
        stmt = stmt.where(Invoice.vendor_id == vendor_id)

    stmt = stmt.limit(1)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()

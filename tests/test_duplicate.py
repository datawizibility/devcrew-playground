import hashlib
from decimal import Decimal
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Invoice, Document
from app.services.duplicate import compute_content_hash, check_content_duplicate, check_metadata_duplicate


async def test_duplicate_detection(test_database):
    raw_content = b"Exact invoice payload binary content"
    chash = compute_content_hash(raw_content)
    assert chash == hashlib.sha256(raw_content).hexdigest()

    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="DupCheckCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            inv = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-DUP-1",
                total_amount=Decimal("5000.00"),
                status="intake",
            )
            session.add(inv)
            await session.flush()

            doc = Document(
                tenant_id=tenant.id,
                invoice_id=inv.id,
                file_name="original.pdf",
                file_type="application/pdf",
                file_size_bytes=len(raw_content),
                content_hash=chash,
                storage_key="path/original.pdf",
            )
            session.add(doc)
            await session.flush()

            # Exact hash match detected
            dup_doc = await check_content_duplicate(session, chash)
            assert dup_doc is not None
            assert dup_doc.id == doc.id

            # Non-existent hash
            no_dup = await check_content_duplicate(session, "non_existent_hash")
            assert no_dup is None

            # Metadata duplicate
            dup_inv = await check_metadata_duplicate(
                session,
                invoice_number="INV-DUP-1",
                total_amount=Decimal("5000.00"),
            )
            assert dup_inv is not None
            assert dup_inv.id == inv.id

from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Invoice, Document
from app.services.extraction import run_extraction_pipeline
from app.services.storage import get_storage


async def test_extraction_pipeline_with_mock_llm(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ExtractionCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            pdf_content = b"%PDF-1.4 Scanned Invoice Mock Bytes"
            storage = get_storage()
            storage_key = storage.upload(
                content=pdf_content,
                filename="scanned.pdf",
                content_type="application/pdf",
                prefix=str(tenant.id),
            )

            invoice = Invoice(
                tenant_id=tenant.id,
                status="intake",
                intake_source="upload",
                is_e_invoice=False,
            )
            session.add(invoice)
            await session.flush()

            doc = Document(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                file_name="scanned.pdf",
                file_type="application/pdf",
                file_size_bytes=len(pdf_content),
                content_hash="mock_hash_scanned",
                storage_key=storage_key,
            )
            session.add(doc)
            await session.flush()
            inv_id = invoice.id

    # Run extraction pipeline
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant.id)
            extracted_inv = await run_extraction_pipeline(session, inv_id)
            assert extracted_inv.status == "extracted"
            assert extracted_inv.invoice_number == "INV-2026-MOCK-001"
            assert extracted_inv.total_amount == Decimal("29500.00")
            assert len(extracted_inv.lines) == 2
            assert extracted_inv.lines[0].item_description == "Industrial Safety Gloves"
            assert extracted_inv.raw_metadata["overall_confidence"] >= 0.85

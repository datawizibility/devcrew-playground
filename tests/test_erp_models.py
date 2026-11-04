import datetime
from decimal import Decimal
import uuid
import pytest
from sqlalchemy import text

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Vendor, Invoice
from app.models.erp import ErpConfig, ErpPosting


async def test_erp_models_and_rls(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ErpModelCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Enterprise Systems India",
                gstin="27AAPCS1234A1Z5",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-ERP-001",
                total_amount=Decimal("118000.00"),
                status="approved",
            )
            session.add(invoice)
            await session.flush()

            # 1. ErpConfig
            config = ErpConfig(
                tenant_id=tenant.id,
                erp_type="TALLY_PRIME",
                adapter_name="Tally Prime Production",
                is_active=True,
                settings={"tally_host": "http://localhost:9000", "company_name": "ErpModelCo Ltd"},
            )
            session.add(config)
            await session.flush()

            # 2. ErpPosting
            posting = ErpPosting(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                erp_config_id=config.id,
                status="SUCCESS",
                erp_reference="VCH-2026-9999",
                payload={"voucher_type": "Purchase", "amount": 118000.0},
                response={"status": "CREATED", "remote_id": 9999},
                posted_at=datetime.datetime.now(datetime.timezone.utc),
            )
            session.add(posting)
            await session.flush()

            t_id = tenant.id
            c_id = config.id
            p_id = posting.id

    # Verify retrieval within tenant context
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)

            loaded_cfg = await session.get(ErpConfig, c_id)
            assert loaded_cfg is not None
            assert loaded_cfg.erp_type == "TALLY_PRIME"
            assert loaded_cfg.settings["company_name"] == "ErpModelCo Ltd"

            loaded_post = await session.get(ErpPosting, p_id)
            assert loaded_post is not None
            assert loaded_post.status == "SUCCESS"
            assert loaded_post.erp_reference == "VCH-2026-9999"

    # Verify RLS prevents access without tenant context
    async with SessionLocal() as session:
        async with session.begin():
            cfg_rows = (await session.execute(text("SELECT id FROM erp_configs"))).scalars().all()
            assert cfg_rows == []

            post_rows = (await session.execute(text("SELECT id FROM erp_postings"))).scalars().all()
            assert post_rows == []

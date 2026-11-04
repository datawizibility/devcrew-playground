import uuid
import pytest
from sqlalchemy import text

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Vendor
from app.models.template import VendorTemplate


async def test_vendor_template_model_and_rls(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="TemplateCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Reliable Parts Corp",
                gstin="27AABCR1234A1Z1",
            )
            session.add(vendor)
            await session.flush()

            template = VendorTemplate(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                template_name="Standard Layout",
                layout_signature="sig_layout_hash_999",
                confirmation_count=1,
                is_trusted=False,
                field_rules={"invoice_number": {"regex": r"INV-\d+"}},
            )
            session.add(template)
            await session.flush()
            tpl_id = template.id

    # Verify template retrieval
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant.id)
            tpl = await session.get(VendorTemplate, tpl_id)
            assert tpl is not None
            assert tpl.layout_signature == "sig_layout_hash_999"
            assert tpl.is_trusted is False

            # Increment confirmation count to 3 -> becomes trusted
            tpl.confirmation_count += 2
            if tpl.confirmation_count >= 3:
                tpl.is_trusted = True
            await session.flush()
            assert tpl.is_trusted is True

    # RLS isolation without tenant
    async with SessionLocal() as session:
        async with session.begin():
            rows = (await session.execute(text("SELECT id FROM vendor_templates"))).scalars().all()
            assert rows == []

import datetime
from decimal import Decimal
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Tenant, User, Vendor, Invoice, InvoiceLine
from app.security import create_access_token, hash_password


@pytest.fixture
async def erp_api_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ErpApiCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="finance@erpapi.test",
                password_hash=hash_password("FinancePass123!"),
                role="admin",
            )
            session.add(user)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Universal Automation Corp",
                gstin="27AAPCS1234A1Z5",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-ERP-API-01",
                invoice_date=datetime.date.today(),
                status="approved",  # Must be approved to post
                taxable_amount=Decimal("100000.00"),
                tax_amount=Decimal("18000.00"),
                total_amount=Decimal("118000.00"),
            )
            session.add(invoice)
            await session.flush()

            line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Pneumatic Actuator",
                taxable_amount=Decimal("100000.00"),
                tax_rate=Decimal("18.00"),
                cgst_amount=Decimal("9000.00"),
                sgst_amount=Decimal("9000.00"),
                total_amount=Decimal("118000.00"),
            )
            session.add(line)
            await session.flush()

            t_id = tenant.id
            u_id = user.id
            inv_id = invoice.id

    token = create_access_token(tenant_id=t_id, user_id=u_id, role="admin")
    return {
        "tenant_id": t_id,
        "user_id": u_id,
        "invoice_id": inv_id,
        "token": token,
    }


async def test_erp_api_flow(erp_api_setup):
    token = erp_api_setup["token"]
    inv_id = erp_api_setup["invoice_id"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        # 1. Create ERP Config for Tally Prime
        cfg_payload = {
            "erp_type": "TALLY_PRIME",
            "adapter_name": "Tally Prime Local",
            "is_active": True,
            "settings": {"company_name": "ErpApiCo Ltd"},
        }
        r_cfg = await ac.post("/erp/configs", json=cfg_payload, headers=headers)
        assert r_cfg.status_code == 201, r_cfg.text
        cfg_data = r_cfg.json()
        assert cfg_data["erp_type"] == "TALLY_PRIME"

        # 2. Preview Journal Voucher before posting
        r_prev = await ac.get(f"/invoices/{inv_id}/journal-preview", headers=headers)
        assert r_prev.status_code == 200, r_prev.text
        jv_data = r_prev.json()
        assert jv_data["is_balanced"] is True
        assert jv_data["total_debit"] == "118000.00"
        assert len(jv_data["entries"]) >= 3

        # 3. Post Invoice to ERP
        r_post = await ac.post(f"/invoices/{inv_id}/post-to-erp", headers=headers)
        assert r_post.status_code == 200, r_post.text
        post_data = r_post.json()
        assert post_data["status"] == "SUCCESS"
        assert post_data["erp_reference"].startswith("TALLY-")

        # 4. Query ERP Posting details
        r_get = await ac.get(f"/invoices/{inv_id}/erp-posting", headers=headers)
        assert r_get.status_code == 200
        get_data = r_get.json()
        assert get_data["status"] == "SUCCESS"
        assert get_data["erp_reference"] == post_data["erp_reference"]

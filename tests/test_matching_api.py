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
async def matching_api_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="MatchApiCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="matching@matchapi.test",
                password_hash=hash_password("MatchSecret123!"),
                role="admin",
            )
            session.add(user)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Apex Hardware Ltd",
                gstin="27AAPCS1234A1Z5",
                pan="AAPCS1234A",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-API-MATCH-01",
                invoice_date=datetime.date.today(),
                status="compliance_passed",
                taxable_amount=Decimal("50000.00"),
                tax_amount=Decimal("9000.00"),
                total_amount=Decimal("59000.00"),
                raw_metadata={"po_number": "PO-API-555"},
            )
            session.add(invoice)
            await session.flush()

            line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Industrial Screws M6",
                hsn_code="73181500",
                quantity=Decimal("500.0000"),
                unit_price=Decimal("100.0000"),
                taxable_amount=Decimal("50000.00"),
                tax_rate=Decimal("18.00"),
                cgst_amount=Decimal("4500.00"),
                sgst_amount=Decimal("4500.00"),
                total_amount=Decimal("59000.00"),
            )
            session.add(line)
            await session.flush()

            t_id = tenant.id
            u_id = user.id
            v_id = vendor.id
            inv_id = invoice.id

    token = create_access_token(tenant_id=t_id, user_id=u_id, role="admin")
    return {
        "tenant_id": t_id,
        "user_id": u_id,
        "vendor_id": v_id,
        "invoice_id": inv_id,
        "token": token,
    }


async def test_matching_api_flow(matching_api_setup):
    token = matching_api_setup["token"]
    vendor_id = matching_api_setup["vendor_id"]
    inv_id = matching_api_setup["invoice_id"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        # 1. Create Purchase Order
        po_payload = {
            "vendor_id": str(vendor_id),
            "po_number": "PO-API-555",
            "po_date": datetime.date.today().isoformat(),
            "currency": "INR",
            "total_amount": "59000.00",
            "lines": [
                {
                    "line_number": 1,
                    "item_code": "SCREW-M6",
                    "item_description": "Industrial Screws M6",
                    "hsn_code": "73181500",
                    "quantity": "500.0000",
                    "unit_price": "100.0000",
                    "taxable_amount": "50000.00",
                    "tax_rate": "18.00",
                    "total_amount": "59000.00",
                }
            ],
        }
        r_po = await ac.post("/purchase-orders", json=po_payload, headers=headers)
        assert r_po.status_code == 201, r_po.text
        po_data = r_po.json()
        po_id = po_data["id"]

        # 2. Create Goods Receipt
        grn_payload = {
            "po_id": po_id,
            "vendor_id": str(vendor_id),
            "grn_number": "GRN-API-555",
            "receipt_date": datetime.date.today().isoformat(),
            "lines": [
                {
                    "line_number": 1,
                    "item_code": "SCREW-M6",
                    "item_description": "Industrial Screws M6",
                    "quantity_received": "500.0000",
                    "quantity_accepted": "500.0000",
                    "quantity_rejected": "0.0000",
                }
            ],
        }
        r_grn = await ac.post("/goods-receipts", json=grn_payload, headers=headers)
        assert r_grn.status_code == 201, r_grn.text

        # 3. Trigger 3-Way Match
        r_match = await ac.post(
            f"/invoices/{inv_id}/match",
            json={"match_type": "3_WAY"},
            headers=headers,
        )
        assert r_match.status_code == 200, r_match.text
        match_data = r_match.json()
        assert match_data["is_matched"] is True
        assert match_data["invoice_status"] == "matched"
        assert match_data["status"] == "MATCHED"

        # 4. Get Match Result
        r_res = await ac.get(f"/invoices/{inv_id}/match-result", headers=headers)
        assert r_res.status_code == 200
        res_data = r_res.json()
        assert res_data["status"] == "MATCHED"
        assert res_data["match_type"] == "3_WAY"

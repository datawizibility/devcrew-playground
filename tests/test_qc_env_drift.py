import datetime
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Invoice, Tenant, User
from app.security import create_access_token, hash_password


@pytest.fixture
async def env_qc_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            t1 = Tenant(name="Tenant Alpha")
            t2 = Tenant(name="Tenant Beta")
            session.add_all([t1, t2])
            await session.flush()
            t1_id = t1.id
            t2_id = t2.id

    # Create Alpha user under Tenant 1 context
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t1_id)
            u1 = User(
                tenant_id=t1_id,
                email="admin@alpha.test",
                password_hash=hash_password("Pass123!"),
                role="admin",
            )
            session.add(u1)
            await session.flush()
            u1_id = u1.id

    # Create Beta user and invoice under Tenant 2 context
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t2_id)
            u2 = User(
                tenant_id=t2_id,
                email="admin@beta.test",
                password_hash=hash_password("Pass123!"),
                role="admin",
            )
            session.add(u2)
            await session.flush()
            u2_id = u2.id

            inv_beta = Invoice(
                tenant_id=t2_id,
                invoice_number="INV-BETA-001",
                invoice_date=datetime.date.today(),
                status="extracted",
                total_amount=Decimal("99000.00"),
            )
            session.add(inv_beta)
            await session.flush()
            inv_beta_id = inv_beta.id

    token_alpha = create_access_token(tenant_id=t1_id, user_id=u1_id, role="admin")
    token_beta = create_access_token(tenant_id=t2_id, user_id=u2_id, role="admin")

    return {
        "tenant_alpha_id": t1_id,
        "tenant_beta_id": t2_id,
        "token_alpha": token_alpha,
        "token_beta": token_beta,
        "inv_beta_id": inv_beta_id,
    }


@pytest.mark.asyncio
async def test_c11_cross_tenant_invoice_isolation(env_qc_setup):
    """C11: Tenant Alpha cannot view Tenant Beta's invoices via GET /invoices or GET /invoices/{id}."""
    setup = env_qc_setup
    headers_alpha = {"Authorization": f"Bearer {setup['token_alpha']}"}
    inv_beta_id = setup["inv_beta_id"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Listing invoices as Tenant Alpha must NOT return Tenant Beta's invoice
        resp = await client.get("/invoices", headers=headers_alpha)
        assert resp.status_code == 200
        invoices = resp.json()
        assert not any(inv["id"] == str(inv_beta_id) for inv in invoices)

        # 2. Directly querying Tenant Beta's invoice ID as Tenant Alpha must return 404
        resp_detail = await client.get(f"/invoices/{inv_beta_id}", headers=headers_alpha)
        assert resp_detail.status_code == 404


@pytest.mark.asyncio
async def test_c12_malformed_einvoice_returns_422_not_500(env_qc_setup):
    """C12: Malformed e-invoice with unparseable date must return HTTP 422, not internal server error 500."""
    setup = env_qc_setup
    headers_alpha = {"Authorization": f"Bearer {setup['token_alpha']}"}

    # E-invoice payload with invalid Dt field ("INVALID-DATE-999")
    malformed_einvoice_json = """
    {
        "DocDtls": {
            "Typ": "INV",
            "No": "INV-MALFORMED-01",
            "Dt": "INVALID-DATE-999"
        },
        "SellerDtls": {
            "Gstin": "27AAPCS1234A1Z5",
            "LglNm": "Seller Corp"
        },
        "BuyerDtls": {
            "Gstin": "29BBBBB1234B1Z2",
            "LglNm": "Buyer Corp"
        },
        "ValDtls": {
            "AssVal": 1000.00,
            "CgstVal": 90.00,
            "SgstVal": 90.00,
            "TotInvVal": 1180.00
        },
        "ItemList": []
    }
    """

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        files = {
            "file": ("malformed_einvoice.json", malformed_einvoice_json.encode(), "application/json"),
        }
        resp = await client.post("/invoices/upload", files=files, headers=headers_alpha)
        # Must return 422 Unprocessable Entity
        assert resp.status_code == 422, f"Malformed e-invoice must return 422, got {resp.status_code}: {resp.text}"
        assert "malformed" in resp.text.lower() or "date" in resp.text.lower()

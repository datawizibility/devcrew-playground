import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Tenant, User
from app.security import create_access_token, hash_password
from app.services.email_ingestion import InboundEmailMessage, process_inbound_email


@pytest.fixture
async def email_test_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Email Intake Enterprise")
            session.add(tenant)
            await session.flush()
            t_id = tenant.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            user = User(
                tenant_id=t_id,
                email="admin@emailintake.test",
                password_hash=hash_password("Password123!"),
                role="admin",
            )
            session.add(user)
            await session.flush()
            u_id = user.id

    token = create_access_token(tenant_id=t_id, user_id=u_id, role="admin")
    return {"tenant_id": t_id, "user_id": u_id, "token": token}


@pytest.mark.asyncio
async def test_process_inbound_email_with_pdf_attachment(email_test_setup):
    tenant_id = email_test_setup["tenant_id"]
    user_id = email_test_setup["user_id"]

    email_msg = InboundEmailMessage(
        from_address="billing@supplier.com",
        to_address="invoices@acme.test",
        subject="Tax Invoice INV-EM-001 from Supplier",
        body_text="Dear Team, please find attached invoice.",
        message_id="<msg-001@supplier.com>",
        attachments=[("invoice_em_001.pdf", b"%PDF-1.4 test invoice content for email ingestion", "application/pdf")],
    )

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            invoices = await process_inbound_email(
                session=session,
                tenant_id=tenant_id,
                actor_user_id=user_id,
                email_msg=email_msg,
            )
            assert len(invoices) == 1
            inv = invoices[0]
            assert inv.intake_source == "email"
            assert inv.raw_metadata.get("email_from") == "billing@supplier.com"
            assert inv.raw_metadata.get("email_subject") == "Tax Invoice INV-EM-001 from Supplier"


@pytest.mark.asyncio
async def test_process_inbound_email_with_einvoice_json(email_test_setup):
    tenant_id = email_test_setup["tenant_id"]
    user_id = email_test_setup["user_id"]

    einv_payload = {
        "Version": "1.1",
        "DocDtls": {"Typ": "INV", "No": "INV-EM-EINV-99", "Dt": "01/11/2026"},
        "SellerDtls": {"Gstin": "27AAPCS1234A1ZN", "LglNm": "Email Seller Ltd", "Loc": "Mumbai"},
        "BuyerDtls": {"Gstin": "27AAACA9999A1ZG", "LglNm": "Acme Industries", "Loc": "Pune"},
        "ItemList": [
            {
                "SlNo": "1",
                "PrdDesc": "Steel Flanges",
                "HsnCd": "7307",
                "Qty": 10.0,
                "UnitPrice": 5000.0,
                "AssAmt": 50000.0,
                "GstRt": 18.0,
                "IgstAmt": 0.0,
                "CgstAmt": 4500.0,
                "SgstAmt": 4500.0,
                "TotItemVal": 59000.0,
            }
        ],
        "ValDtls": {
            "AssVal": 50000.0,
            "CgstVal": 4500.0,
            "SgstVal": 4500.0,
            "IgstVal": 0.0,
            "TotInvVal": 59000.0,
        },
        "Irn": "f1f2f3f40123456789abcdef0123456789abcdef0123456789abcdef01234567",
        "AckNo": 1234567890,
        "AckDt": "2026-11-01 10:00:00",
    }

    email_msg = InboundEmailMessage(
        from_address="einv@emailseller.test",
        to_address="invoices@acme.test",
        subject="Signed E-Invoice INV-EM-EINV-99",
        body_text="Official NIC IRP e-invoice attached.",
        message_id="<einv-002@emailseller.test>",
        attachments=[("e_invoice.json", json.dumps(einv_payload).encode("utf-8"), "application/json")],
    )

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            invoices = await process_inbound_email(
                session=session,
                tenant_id=tenant_id,
                actor_user_id=user_id,
                email_msg=email_msg,
            )
            assert len(invoices) == 1
            inv = invoices[0]
            assert inv.is_e_invoice is True
            assert inv.invoice_number == "INV-EM-EINV-99"
            assert inv.intake_source == "email"
            assert inv.status == "compliance_passed"


@pytest.mark.asyncio
async def test_inbound_email_simulate_api(email_test_setup):
    token = email_test_setup["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Simulate inbound email from a supplier
        payload = {
            "sender": "accounts@tatasteel.test",
            "subject": "Tax Invoice #INV-TATA-774 for Raw Materials",
            "invoice_type": "einvoice",
            "invoice_number": "INV-TATA-774",
            "amount": 118000.0,
        }
        res = await client.post("/inbound-email/simulate", json=payload, headers=headers)
        assert res.status_code == 201
        data = res.json()
        assert data["success"] is True
        assert data["invoices_created"] == 1
        assert data["sender"] == "accounts@tatasteel.test"
        assert "INV-TATA-774" in data["invoices"][0]["invoice_number"]

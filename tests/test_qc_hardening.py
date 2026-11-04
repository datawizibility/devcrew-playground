import datetime
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Invoice, Tenant, User, Vendor
from app.security import create_access_token, hash_password
from app.services.compliance.msme import evaluate_msme_status
from app.services.compliance.runner import run_compliance_gate
from app.services.matching.runner import run_matching_pipeline


@pytest.fixture
async def hardening_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            t = Tenant(name="Hardening Tenant")
            session.add(t)
            await session.flush()
            t_id = t.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            u = User(
                tenant_id=t_id,
                email="admin@hardening.test",
                password_hash=hash_password("Pass123!"),
                role="admin",
            )
            session.add(u)
            await session.flush()
            u_id = u.id

    token = create_access_token(tenant_id=t_id, user_id=u_id, role="admin")
    return {"tenant_id": t_id, "user_id": u_id, "token": token}


@pytest.mark.asyncio
async def test_important2_upload_file_size_and_mime_validation(hardening_setup):
    token = hardening_setup["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Disallowed MIME / file extension (.exe) -> 400 Bad Request
        disallowed_file = {"file": ("malware.exe", b"MZ\x90\x00\x03\x00\x00\x00", "application/x-dosexec")}
        res = await ac.post("/invoices/upload", files=disallowed_file, headers=headers)
        assert res.status_code == 400
        assert "Unsupported file type" in res.json()["detail"]

        # 2. Oversized file (>25MB) -> 413 Payload Too Large
        huge_data = b"0" * (26 * 1024 * 1024)
        huge_file = {"file": ("huge_invoice.pdf", huge_data, "application/pdf")}
        res = await ac.post("/invoices/upload", files=huge_file, headers=headers)
        assert res.status_code == 413
        assert "File size exceeds" in res.json()["detail"]


@pytest.mark.asyncio
async def test_important2_download_document_security_headers(hardening_setup):
    token = hardening_setup["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        pdf_content = b"%PDF-1.4 test invoice content"
        res = await ac.post(
            "/invoices/upload",
            files={"file": ("safe_invoice.pdf", pdf_content, "application/pdf")},
            headers=headers,
        )
        assert res.status_code == 201
        inv_id = res.json()["invoice_id"]

        # Download document
        dl_res = await ac.get(f"/invoices/{inv_id}/document", headers=headers)
        assert dl_res.status_code == 200
        assert dl_res.headers.get("X-Content-Type-Options") == "nosniff"


@pytest.mark.asyncio
async def test_important1_state_machine_preconditions(hardening_setup):
    tenant_id = hardening_setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            vendor = Vendor(
                tenant_id=tenant_id,
                legal_name="State Machine Supplier Ltd",
                gstin="27ABCDE1234F1Z5",
                is_active=True,
            )
            session.add(vendor)
            await session.flush()

            # Invoice already posted to ERP
            posted_invoice = Invoice(
                tenant_id=tenant_id,
                vendor_id=vendor.id,
                invoice_number="INV-POSTED-999",
                invoice_date=datetime.date.today(),
                total_amount=Decimal("1000.00"),
                taxable_amount=Decimal("1000.00"),
                tax_amount=Decimal("0.00"),
                status="posted",
                raw_metadata={"recipient_gstin": "27ABCDE1234F1Z5"},
            )
            session.add(posted_invoice)
            await session.flush()
            inv_id = posted_invoice.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            # 1. Rerunning compliance gate must NOT reset status to compliance_passed
            await run_compliance_gate(session, inv_id, tenant_id)
            inv = await session.get(Invoice, inv_id)
            assert inv.status == "posted"

            # 2. Rerunning matching pipeline must NOT reset status to matched / matching_failed
            await run_matching_pipeline(session, inv_id, tenant_id)
            inv = await session.get(Invoice, inv_id)
            assert inv.status == "posted"


@pytest.mark.asyncio
async def test_important9_msme_default_unwritten_agreement_15_days():
    # Under Section 15 of MSMED Act 2006, absent an explicit written agreement, the statutory deadline is 15 days.
    # An invoice dated 20 days ago without written agreement must be BREACHED.
    today = datetime.date.today()
    twenty_days_ago = today - datetime.timedelta(days=20)

    # evaluate_msme_status without agreement (default has_written_agreement=False)
    result = evaluate_msme_status(invoice_date=twenty_days_ago, as_of_date=today)
    assert result.days_allowed == 15
    assert result.has_written_agreement is False
    assert result.is_breached is True

    # With explicit written agreement, allowed days is agreement_days capped at 45
    result_with_agreement = evaluate_msme_status(
        invoice_date=twenty_days_ago,
        as_of_date=today,
        has_written_agreement=True,
        agreement_days=45,
    )
    assert result_with_agreement.days_allowed == 45
    assert result_with_agreement.is_breached is False

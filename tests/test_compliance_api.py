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
async def compliance_test_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ComplianceApiCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="finops@complianceapi.test",
                password_hash=hash_password("ComplianceSecret123!"),
                role="admin",
            )
            session.add(user)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Verified Supplier Ltd",
                gstin="27AAPFU0939F1ZV",
                pan="AAAPA1234F",
                is_msme=True,
                udyam_number="UDYAM-MH-01-0004567",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-API-COMP-01",
                invoice_date=datetime.date.today(),
                status="extracted",
                is_e_invoice=False,
                taxable_amount=Decimal("50000.00"),
                tax_amount=Decimal("9000.00"),
                total_amount=Decimal("59000.00"),
                raw_metadata={"recipient_gstin": "27AABCR1234A1Z1"},
            )
            session.add(invoice)
            await session.flush()

            line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Cloud Security Audit",
                hsn_code="998313",
                taxable_amount=Decimal("50000.00"),
                tax_rate=Decimal("18.00"),
                cgst_amount=Decimal("4500.00"),
                sgst_amount=Decimal("4500.00"),
                igst_amount=Decimal("0.00"),
                total_amount=Decimal("59000.00"),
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


async def test_compliance_api_check_and_results(compliance_test_setup):
    token = compliance_test_setup["token"]
    inv_id = compliance_test_setup["invoice_id"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        # 1. Trigger compliance check
        resp = await ac.post(f"/invoices/{inv_id}/check-compliance", headers=headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["invoice_id"] == str(inv_id)
        assert data["invoice_status"] == "compliance_passed"
        assert len(data["results"]) >= 4

        # 2. Get compliance results
        resp_res = await ac.get(f"/invoices/{inv_id}/compliance-results", headers=headers)
        assert resp_res.status_code == 200
        results = resp_res.json()
        assert len(results) >= 4
        check_codes = [r["check_code"] for r in results]
        assert "GSTIN_FORMAT" in check_codes
        assert "GSTIN_STATUS" in check_codes
        assert "POS_TAX_TYPE" in check_codes
        assert "MSME_43BH" in check_codes


async def test_compliance_api_rules_management(compliance_test_setup):
    token = compliance_test_setup["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        # Create/Update custom rule config
        payload = {
            "rule_code": "MSME_43BH",
            "rule_name": "MSME Payment Guard",
            "is_enabled": True,
            "severity": "WARN",  # downgrade to WARN
            "parameters": {"max_payment_days": 45},
        }
        resp = await ac.post("/compliance/rules", json=payload, headers=headers)
        assert resp.status_code == 200, resp.text
        rule_data = resp.json()
        assert rule_data["rule_code"] == "MSME_43BH"
        assert rule_data["severity"] == "WARN"

        # List rules
        resp_list = await ac.get("/compliance/rules", headers=headers)
        assert resp_list.status_code == 200
        rules = resp_list.json()
        assert any(r["rule_code"] == "MSME_43BH" for r in rules)

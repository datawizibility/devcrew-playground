import datetime
from decimal import Decimal
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Invoice, InvoiceLine, Tenant, User, Vendor
from app.models.compliance import ComplianceResult
from app.security import create_access_token, hash_password


@pytest.fixture
async def analytics_api_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="AnalyticsApiCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="cfo@analyticsapi.test",
                password_hash=hash_password("AnalyticsPass123!"),
                role="admin",
            )
            session.add(user)

            vendor_msme = Vendor(
                tenant_id=tenant.id,
                legal_name="Small Tech Supplies",
                gstin="27AAPCS9999A1Z1",
                pan="AAPCS9999A",
                is_msme=True,
                udyam_number="UDYAM-MH-02-0054321",
            )
            session.add(vendor_msme)
            await session.flush()

            as_of_date = datetime.date(2026, 11, 1)

            # Invoice 1: Matched, 10 days old, e-invoice
            inv1 = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-AAPI-01",
                invoice_date=as_of_date - datetime.timedelta(days=10),
                status="matched",
                is_e_invoice=True,
                taxable_amount=Decimal("50000.00"),
                tax_amount=Decimal("9000.00"),
                total_amount=Decimal("59000.00"),
            )
            # Invoice 2: Compliance failed, 40 days old
            inv2 = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-AAPI-02",
                invoice_date=as_of_date - datetime.timedelta(days=40),
                status="compliance_failed",
                is_e_invoice=False,
                taxable_amount=Decimal("20000.00"),
                tax_amount=Decimal("3600.00"),
                total_amount=Decimal("23600.00"),
            )
            session.add_all([inv1, inv2])
            await session.flush()

            line2 = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=inv2.id,
                line_number=1,
                item_description="Precision Tools",
                taxable_amount=Decimal("20000.00"),
                cgst_amount=Decimal("1800.00"),
                sgst_amount=Decimal("1800.00"),
                total_amount=Decimal("23600.00"),
            )
            session.add(line2)

            res_tds = ComplianceResult(
                tenant_id=tenant.id,
                invoice_id=inv1.id,
                check_code="TDS_APPLICABILITY",
                status="PASS",
                severity="WARN",
                message="TDS calculated",
                evidence={"section_code": "194C", "tds_amount": "500.00"},
            )
            session.add(res_tds)
            await session.flush()

            token = create_access_token(
                tenant_id=str(tenant.id),
                user_id=str(user.id),
                role=user.role,
            )

    return {
        "tenant_id": tenant.id,
        "token": token,
        "as_of_date": as_of_date,
    }


@pytest.mark.asyncio
async def test_get_analytics_overview_endpoint(analytics_api_setup):
    token = analytics_api_setup["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/analytics/overview", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_invoices"] == 2
        assert float(data["total_payable_amount"]) == 82600.00
        assert data["touchless"]["total_invoices"] == 2
        assert data["touchless"]["touchless_invoices"] == 1
        assert float(data["touchless"]["touchless_rate_pct"]) == 50.00
        assert data["by_status"]["matched"]["count"] == 1
        assert data["by_status"]["compliance_failed"]["count"] == 1


@pytest.mark.asyncio
async def test_get_analytics_aging_endpoint(analytics_api_setup):
    token = analytics_api_setup["token"]
    as_of_date = analytics_api_setup["as_of_date"].isoformat()
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(f"/analytics/aging?as_of_date={as_of_date}", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_count"] == 2
        assert float(data["total_amount"]) == 82600.00
        # 10 days old -> 0_15_days
        assert data["buckets"]["0_15_days"]["count"] == 1
        assert float(data["buckets"]["0_15_days"]["total_amount"]) == 59000.00
        # 40 days old -> 31_45_days
        assert data["buckets"]["31_45_days"]["count"] == 1
        assert float(data["buckets"]["31_45_days"]["total_amount"]) == 23600.00


@pytest.mark.asyncio
async def test_get_analytics_compliance_endpoint(analytics_api_setup):
    token = analytics_api_setup["token"]
    as_of_date = analytics_api_setup["as_of_date"].isoformat()
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(f"/analytics/compliance?as_of_date={as_of_date}", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        # MSME
        assert data["msme_countdown"]["safe_count"] == 1
        assert float(data["msme_countdown"]["safe_amount"]) == 59000.00
        assert data["msme_countdown"]["warning_count"] == 1
        assert float(data["msme_countdown"]["warning_amount"]) == 23600.00
        assert float(data["msme_countdown"]["total_msme_liability"]) == 82600.00
        # ITC at Risk
        assert data["itc_at_risk"]["at_risk_invoices_count"] == 1
        assert float(data["itc_at_risk"]["cgst_at_risk"]) == 1800.00
        assert float(data["itc_at_risk"]["sgst_at_risk"]) == 1800.00
        assert float(data["itc_at_risk"]["total_itc_at_risk"]) == 3600.00
        # TDS
        assert len(data["tds_quarterly"]) == 1
        assert data["tds_quarterly"][0]["section_code"] == "194C"
        assert float(data["tds_quarterly"][0]["total_withheld"]) == 500.00


@pytest.mark.asyncio
async def test_analytics_endpoints_require_auth():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        r1 = await client.get("/analytics/overview")
        assert r1.status_code == 401
        r2 = await client.get("/analytics/aging")
        assert r2.status_code == 401
        r3 = await client.get("/analytics/compliance")
        assert r3.status_code == 401

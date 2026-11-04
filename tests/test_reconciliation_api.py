import datetime
from decimal import Decimal
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Invoice, Tenant, User, Vendor
from app.security import create_access_token, hash_password


@pytest.fixture
async def reconciliation_api_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ReconApiCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="taxlead@reconapi.test",
                password_hash=hash_password("TaxLeadPass123!"),
                role="admin",
            )
            session.add(user)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Indian Industrial Supplies",
                gstin="27AAPCS5555A1Z4",
                is_msme=True,
            )
            session.add(vendor)
            await session.flush()

            as_of_date = datetime.date(2026, 11, 1)

            # Invoice 1: 10 days old, approved
            inv1 = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV/2026/901",
                invoice_date=as_of_date - datetime.timedelta(days=10),
                status="approved",
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                tax_amount=Decimal("1800.00"),
            )
            # Invoice 2: 50 days old, MSME breach
            inv2 = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV/2026/902",
                invoice_date=as_of_date - datetime.timedelta(days=50),
                status="approved",
                total_amount=Decimal("23600.00"),
                taxable_amount=Decimal("20000.00"),
                tax_amount=Decimal("3600.00"),
            )
            session.add_all([inv1, inv2])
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
async def test_gstr2b_upload_and_reconciliation_endpoints(reconciliation_api_setup):
    token = reconciliation_api_setup["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # 1. Upload GSTR-2B statement
        gstr_data = {
            "filing_period": "11-2026",
            "data": {
                "b2b": [
                    {
                        "ctin": "27AAPCS5555A1Z4",
                        "cname": "Indian Industrial Supplies",
                        "inv": [
                            {
                                "inum": "INV/2026/901",
                                "idt": "22-10-2026",
                                "val": 11800.0,
                                "inv_typ": "R",
                                "itcavl": "Y",
                                "items": [
                                    {
                                        "num": 1,
                                        "txval": 10000.0,
                                        "camt": 900.0,
                                        "samt": 900.0,
                                        "iamt": 0.0,
                                    }
                                ],
                            }
                        ],
                    }
                ]
            },
        }

        resp_up = await client.post("/reconciliation/gstr2b/upload", json=gstr_data, headers=headers)
        assert resp_up.status_code == 201
        up_json = resp_up.json()
        assert up_json["entries_created"] == 1
        assert up_json["filing_period"] == "11-2026"

        # 2. Run reconciliation sweep
        resp_run = await client.post(
            "/reconciliation/run",
            json={"filing_period": "11-2026"},
            headers=headers,
        )
        assert resp_run.status_code == 200
        run_json = resp_run.json()
        assert run_json["total_records"] == 2
        assert run_json["exact_matches"] == 1
        assert run_json["missing_in_gstr2b"] == 1

        # 3. Query reconciliation summary
        resp_get = await client.get("/reconciliation/summary?filing_period=11-2026", headers=headers)
        assert resp_get.status_code == 200
        get_json = resp_get.json()
        assert get_json["total_records"] == 2
        assert get_json["exact_matches"] == 1
        assert get_json["missing_in_gstr2b"] == 1
        assert float(get_json["itc_eligible_tax"]) == 1800.00
        assert float(get_json["itc_at_risk_tax"]) == 3600.00


@pytest.mark.asyncio
async def test_msme_escalate_endpoint(reconciliation_api_setup):
    token = reconciliation_api_setup["token"]
    as_of_date = reconciliation_api_setup["as_of_date"].isoformat()
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            f"/reconciliation/msme-escalate?as_of_date={as_of_date}",
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_scanned"] == 2
        assert data["breached_count"] == 1
        assert len(data["alerts"]) == 1
        assert data["alerts"][0]["status"] == "BREACHED"
        assert data["alerts"][0]["invoice_number"] == "INV/2026/902"


@pytest.mark.asyncio
async def test_reconciliation_requires_auth():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        r1 = await client.post("/reconciliation/gstr2b/upload", json={})
        assert r1.status_code == 401
        r2 = await client.post("/reconciliation/run", json={})
        assert r2.status_code == 401
        r3 = await client.get("/reconciliation/summary")
        assert r3.status_code == 401
        r4 = await client.post("/reconciliation/msme-escalate")
        assert r4.status_code == 401

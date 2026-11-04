import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


async def test_audit_events_recorded_and_immutable(test_database):
    body = client.post(
        "/tenants/bootstrap",
        json={
            "name": "AuditCo",
            "admin_email": "admin@auditco.test",
            "admin_password": "supersecret",
        },
    ).json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}

    r = client.post("/vendors", headers=headers, json={"legal_name": "Audit Vendor"})
    assert r.status_code == 201

    r = client.get("/audit-events", headers=headers)
    assert r.status_code == 200
    events = r.json()
    assert any(e["action"] == "vendor.created" for e in events)

    import uuid as uuid_mod

    from sqlalchemy import text as sa_text

    from app.db import SessionLocal, set_tenant

    with pytest.raises(Exception):
        async with SessionLocal() as session:
            async with session.begin():
                await set_tenant(session, uuid_mod.UUID(body["tenant_id"]))
                await session.execute(sa_text("UPDATE audit_events SET action = 'tampered'"))

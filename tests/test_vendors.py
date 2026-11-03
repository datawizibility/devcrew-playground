import httpx
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _bootstrap() -> dict:
    r = client.post(
        "/tenants/bootstrap",
        json={
            "name": "VendorTestCo",
            "admin_email": "ap@vendortest.test",
            "admin_password": "supersecret",
        },
    )
    return r.json()


def test_vendor_crud_scoped_to_tenant(test_database):
    body = _bootstrap()
    token = body["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Create
    r = client.post(
        "/vendors",
        headers=headers,
        json={
            "legal_name": "Sharma Steel Traders",
            "gstin": "27AAPCS1234A1Z5",
            "pan": "AAPCS1234A",
            "is_msme": True,
        },
    )
    assert r.status_code == 201, r.text
    vendor = r.json()
    assert vendor["legal_name"] == "Sharma Steel Traders"
    assert vendor["is_msme"] is True

    # List
    r = client.get("/vendors", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 1

    # Get one
    r = client.get(f"/vendors/{vendor['id']}", headers=headers)
    assert r.status_code == 200

    # Patch
    r = client.patch(
        f"/vendors/{vendor['id']}",
        headers=headers,
        json={"email": "billing@sharmasteel.test"},
    )
    assert r.status_code == 200
    assert r.json()["email"] == "billing@sharmasteel.test"

    # Unauthenticated access rejected
    r = client.get("/vendors")
    assert r.status_code == 401

import io
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _get_auth():
    r = client.post(
        "/tenants/bootstrap",
        json={
            "name": "ExtractionApiCo",
            "admin_email": "admin@extractapi.test",
            "admin_password": "supersecretpassword",
        },
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_trigger_extraction_and_confirm_workflow(test_database):
    headers = _get_auth()

    # 1. Upload a regular PDF invoice
    pdf_content = b"%PDF-1.4 Scanned Test PDF Invoice"
    files = {"file": ("inv_scanned.pdf", io.BytesIO(pdf_content), "application/pdf")}
    r_up = client.post("/invoices/upload", headers=headers, files=files)
    assert r_up.status_code == 201
    inv_id = r_up.json()["invoice_id"]
    assert r_up.json()["status"] == "intake"

    # 2. Trigger extraction
    r_ext = client.post(f"/invoices/{inv_id}/extract", headers=headers)
    assert r_ext.status_code == 200, r_ext.text
    inv_data = r_ext.json()
    assert inv_data["status"] == "extracted"
    assert inv_data["invoice_number"] == "INV-2026-MOCK-001"
    assert len(inv_data["lines"]) == 2

    # 3. Get extracted data with confidence
    r_meta = client.get(f"/invoices/{inv_id}/extracted-data", headers=headers)
    assert r_meta.status_code == 200
    meta = r_meta.json()
    assert "header" in meta
    assert meta["overall_confidence"] >= 0.85

    # 4. Confirm extraction (with optional human correction)
    r_conf = client.post(
        f"/invoices/{inv_id}/confirm",
        headers=headers,
        json={"invoice_number": "INV-2026-CORRECTED-001"},
    )
    assert r_conf.status_code == 200
    confirmed_inv = r_conf.json()
    assert confirmed_inv["invoice_number"] == "INV-2026-CORRECTED-001"
    assert confirmed_inv["status"] == "extracted"

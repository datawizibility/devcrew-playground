import io
import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app

client = TestClient(app)

SAMPLE_IRP = {
    "Version": "1.1",
    "DocDtls": {
        "Typ": "INV",
        "No": "INV-IRP-999",
        "Dt": "20/10/2026"
    },
    "SellerDtls": {
        "Gstin": "27AAPCS1234A1Z5",
        "LglNm": "Super Steel Industries",
        "Loc": "Mumbai"
    },
    "BuyerDtls": {
        "Gstin": "29BBBBB1234B1Z2",
        "LglNm": "Acme Manufacturing",
        "Loc": "Bengaluru"
    },
    "ItemList": [
        {
            "SlNo": "1",
            "PrdDesc": "Steel Rod 12mm",
            "HsnCd": "7214",
            "Qty": 5.0,
            "UnitPrice": 50000.0,
            "AssAmt": 250000.0,
            "GstRt": 18.0,
            "IgstAmt": 45000.0,
            "CgstAmt": 0.0,
            "SgstAmt": 0.0,
            "TotItemVal": 295000.0
        }
    ],
    "ValDtls": {
        "AssVal": 250000.0,
        "CgstVal": 0.0,
        "SgstVal": 0.0,
        "IgstVal": 45000.0,
        "TotInvVal": 295000.0
    },
    "Irn": "a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef0123",
    "AckNo": 10987654321,
    "AckDt": "2026-10-20 10:00:00"
}


def _get_auth():
    r = client.post(
        "/tenants/bootstrap",
        json={
            "name": "IntakeTestCo",
            "admin_email": "admin@intaketest.test",
            "admin_password": "supersecretpassword",
        },
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_pdf_invoice_upload_and_download(test_database):
    headers = _get_auth()
    pdf_content = b"%PDF-1.4 Fake PDF Content for Invoice"
    files = {"file": ("my_invoice.pdf", io.BytesIO(pdf_content), "application/pdf")}

    r = client.post("/invoices/upload", headers=headers, files=files)
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["status"] == "intake"
    assert res["is_e_invoice"] is False
    inv_id = res["invoice_id"]

    # Duplicate upload of exact same file must return 409 Conflict
    dup_files = {"file": ("my_invoice.pdf", io.BytesIO(pdf_content), "application/pdf")}
    r_dup = client.post("/invoices/upload", headers=headers, files=dup_files)
    assert r_dup.status_code == 409

    # Retrieve invoice
    r_get = client.get(f"/invoices/{inv_id}", headers=headers)
    assert r_get.status_code == 200
    inv = r_get.json()
    assert inv["id"] == inv_id
    assert len(inv["documents"]) == 1
    assert inv["documents"][0]["file_name"] == "my_invoice.pdf"

    # Download document
    r_doc = client.get(f"/invoices/{inv_id}/document", headers=headers)
    assert r_doc.status_code == 200
    assert r_doc.content == pdf_content


def test_einvoice_json_upload_deterministic_extraction(test_database):
    headers = _get_auth()
    json_bytes = json.dumps(SAMPLE_IRP).encode("utf-8")
    files = {"file": ("einvoice.json", io.BytesIO(json_bytes), "application/json")}

    r = client.post("/invoices/upload", headers=headers, files=files)
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["status"] == "extracted"
    assert res["is_e_invoice"] is True
    inv_id = res["invoice_id"]

    # Verify extracted invoice fields & lines
    r_get = client.get(f"/invoices/{inv_id}", headers=headers)
    assert r_get.status_code == 200
    inv = r_get.json()
    assert inv["invoice_number"] == "INV-IRP-999"
    assert inv["total_amount"] == 295000.0 or inv["total_amount"] == "295000.00"
    assert inv["irn"] == SAMPLE_IRP["Irn"]
    assert len(inv["lines"]) == 1
    assert inv["lines"][0]["item_description"] == "Steel Rod 12mm"
    assert inv["lines"][0]["hsn_code"] == "7214"


def test_list_invoices_scoped_to_tenant(test_database):
    headers = _get_auth()
    r = client.get("/invoices", headers=headers)
    assert r.status_code == 200
    assert isinstance(r.json(), list)

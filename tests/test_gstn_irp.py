import pytest
from decimal import Decimal

from app.services.compliance.gstn import (
    validate_gstin_format,
    is_valid_gstin_checksum,
    get_state_from_gstin,
    verify_gst_tax_type,
    MockGSTNClient,
    GstinStatusResult,
)
from app.services.compliance.irp import (
    validate_irn_format,
    MockIRPClient,
    IrpValidationResult,
)


def test_gstin_format_and_state():
    # Valid GSTIN: 27AAPFU0939F1ZV
    assert validate_gstin_format("27AAPFU0939F1ZV") is True
    assert get_state_from_gstin("27AAPFU0939F1ZV") == "27"

    # Invalid length/characters
    assert validate_gstin_format("INVALID_GSTIN") is False
    assert validate_gstin_format("27AAPFU0939F1Z") is False  # 14 chars
    assert validate_gstin_format("27AAPFU0939F1ZV9") is False  # 16 chars


def test_gstin_checksum_verification():
    # Valid checksum
    assert is_valid_gstin_checksum("27AAPFU0939F1ZV") is True
    # Tampered last digit
    assert is_valid_gstin_checksum("27AAPFU0939F1ZA") is False


def test_gst_tax_type_verification():
    # Intra-state: 27 (MH) to 27 (MH) -> CGST + SGST expected
    res_intra = verify_gst_tax_type(
        supplier_gstin="27AAPFU0939F1ZV",
        recipient_gstin="27AABCR1234A1Z1",
        cgst=Decimal("900.00"),
        sgst=Decimal("900.00"),
        igst=Decimal("0.00"),
    )
    assert res_intra.is_valid is True
    assert res_intra.tax_type == "INTRA_STATE"

    # Intra-state error: IGST charged instead of CGST/SGST
    res_intra_err = verify_gst_tax_type(
        supplier_gstin="27AAPFU0939F1ZV",
        recipient_gstin="27AABCR1234A1Z1",
        cgst=Decimal("0.00"),
        sgst=Decimal("0.00"),
        igst=Decimal("1800.00"),
    )
    assert res_intra_err.is_valid is False
    assert "Intra-state transaction requires CGST and SGST" in res_intra_err.message

    # Inter-state: 27 (MH) to 29 (KA) -> IGST expected
    res_inter = verify_gst_tax_type(
        supplier_gstin="27AAPFU0939F1ZV",
        recipient_gstin="29ABCDE1234F1Z5",
        cgst=Decimal("0.00"),
        sgst=Decimal("0.00"),
        igst=Decimal("1800.00"),
    )
    assert res_inter.is_valid is True
    assert res_inter.tax_type == "INTER_STATE"


@pytest.mark.asyncio
async def test_mock_gstn_client():
    client = MockGSTNClient()
    
    # Active GSTIN
    res = await client.verify_gstin("27AAPFU0939F1ZV")
    assert res.is_active is True
    assert res.status == "ACTIVE"
    assert res.taxpayer_type == "Regular"

    # Test fixture for cancelled GSTIN
    client.set_status("27CANCELLED1234Z", status="CANCELLED", is_active=False)
    res_cancelled = await client.verify_gstin("27CANCELLED1234Z")
    assert res_cancelled.is_active is False
    assert res_cancelled.status == "CANCELLED"


def test_irn_format_validation():
    valid_irn = "3b08e24483a91bda4f8dd2e864ee055bcf74bfd4e0e5616641ab48e71c9b31d4"
    assert validate_irn_format(valid_irn) is True

    # Invalid length (63 characters)
    assert validate_irn_format(valid_irn[:-1]) is False
    # Non-hex characters
    assert validate_irn_format("z" * 64) is False


@pytest.mark.asyncio
async def test_mock_irp_client():
    client = MockIRPClient()
    valid_irn = "3b08e24483a91bda4f8dd2e864ee055bcf74bfd4e0e5616641ab48e71c9b31d4"
    
    result = await client.verify_irn(
        irn=valid_irn,
        supplier_gstin="27AAPFU0939F1ZV",
        doc_number="INV-2026-001",
    )
    assert result.is_valid is True
    assert result.irn == valid_irn

    # Mismatched IRN
    client.register_irn(valid_irn, status="CANCELLED")
    res_cancelled = await client.verify_irn(
        irn=valid_irn,
        supplier_gstin="27AAPFU0939F1ZV",
        doc_number="INV-2026-001",
    )
    assert res_cancelled.is_valid is False
    assert "CANCELLED" in res_cancelled.message

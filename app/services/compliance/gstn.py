import re
from decimal import Decimal
from typing import NamedTuple, Protocol
from pydantic import BaseModel, Field

GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def validate_gstin_format(gstin: str | None) -> bool:
    if not gstin or not isinstance(gstin, str):
        return False
    return bool(GSTIN_REGEX.match(gstin.strip().upper()))


def calculate_gstin_check_digit(gstin_14: str) -> str:
    """Computes the 15th check digit according to GSTN Luhn modulo 36 algorithm."""
    gstin_14 = gstin_14.strip().upper()
    total = 0
    for i in range(14):
        c = gstin_14[i]
        val = GST_CHARS.index(c)
        factor = 1 if (i % 2 == 0) else 2
        prod = val * factor
        total += (prod // 36) + (prod % 36)
    rem = total % 36
    check_code = (36 - rem) % 36
    return GST_CHARS[check_code]


def is_valid_gstin_checksum(gstin: str | None) -> bool:
    if not validate_gstin_format(gstin):
        return False
    gstin = gstin.strip().upper()  # type: ignore[union-attr]
    expected_check = calculate_gstin_check_digit(gstin[:14])
    return gstin[14] == expected_check


def get_state_from_gstin(gstin: str | None) -> str | None:
    if not gstin or len(gstin.strip()) < 2:
        return None
    return gstin.strip()[:2]


class TaxTypeResult(NamedTuple):
    is_valid: bool
    tax_type: str  # "INTRA_STATE", "INTER_STATE", "INVALID"
    message: str


def verify_gst_tax_type(
    supplier_gstin: str | None,
    recipient_gstin: str | None,
    cgst: Decimal = Decimal("0.00"),
    sgst: Decimal = Decimal("0.00"),
    igst: Decimal = Decimal("0.00"),
) -> TaxTypeResult:
    """Verifies that CGST+SGST is used for intra-state and IGST for inter-state."""
    supplier_state = get_state_from_gstin(supplier_gstin)
    recipient_state = get_state_from_gstin(recipient_gstin)

    if not supplier_state or not recipient_state:
        return TaxTypeResult(
            is_valid=False,
            tax_type="UNKNOWN",
            message="Supplier or recipient GSTIN missing/invalid state code",
        )

    is_intra_state = supplier_state == recipient_state

    if is_intra_state:
        if igst > Decimal("0.00"):
            return TaxTypeResult(
                is_valid=False,
                tax_type="INTRA_STATE",
                message=f"Intra-state transaction requires CGST and SGST, but IGST was charged (₹{igst})",
            )
        return TaxTypeResult(
            is_valid=True,
            tax_type="INTRA_STATE",
            message="Intra-state GST tax components verified",
        )
    else:
        if cgst > Decimal("0.00") or sgst > Decimal("0.00"):
            return TaxTypeResult(
                is_valid=False,
                tax_type="INTER_STATE",
                message=f"Inter-state transaction requires IGST, but CGST (₹{cgst}) or SGST (₹{sgst}) was charged",
            )
        return TaxTypeResult(
            is_valid=True,
            tax_type="INTER_STATE",
            message="Inter-state IGST tax component verified",
        )


class GstinStatusResult(BaseModel):
    gstin: str
    legal_name: str
    trade_name: str | None = None
    status: str = "ACTIVE"  # ACTIVE, CANCELLED, SUSPENDED
    constitution_of_business: str = "Private Limited Company"
    taxpayer_type: str = "Regular"  # Regular, Composition, SEZ
    state_code: str
    is_valid_format: bool = True
    is_active: bool = True


class GSTNClient(Protocol):
    async def verify_gstin(self, gstin: str) -> GstinStatusResult:
        ...


class MockGSTNClient:
    def __init__(self) -> None:
        self._overrides: dict[str, dict] = {}

    def set_status(self, gstin: str, status: str = "ACTIVE", is_active: bool = True, taxpayer_type: str = "Regular") -> None:
        self._overrides[gstin.strip().upper()] = {
            "status": status,
            "is_active": is_active,
            "taxpayer_type": taxpayer_type,
        }

    async def verify_gstin(self, gstin: str) -> GstinStatusResult:
        clean = gstin.strip().upper()
        state = get_state_from_gstin(clean) or "00"
        is_fmt = validate_gstin_format(clean)

        if clean in self._overrides:
            data = self._overrides[clean]
            return GstinStatusResult(
                gstin=clean,
                legal_name=f"Mock Enterprise for {clean}",
                trade_name=f"Mock Trade {clean}",
                status=data["status"],
                constitution_of_business="Private Limited Company",
                taxpayer_type=data.get("taxpayer_type", "Regular"),
                state_code=state,
                is_valid_format=is_fmt,
                is_active=data["is_active"],
            )

        return GstinStatusResult(
            gstin=clean,
            legal_name=f"Verified Vendor {clean}",
            trade_name=f"Vendor {clean}",
            status="ACTIVE",
            constitution_of_business="Private Limited Company",
            taxpayer_type="Regular",
            state_code=state,
            is_valid_format=is_fmt,
            is_active=True,
        )

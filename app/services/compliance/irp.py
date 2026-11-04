import re
from typing import Protocol
from pydantic import BaseModel

IRN_REGEX = re.compile(r"^[a-fA-F0-9]{64}$")


def validate_irn_format(irn: str | None) -> bool:
    if not irn or not isinstance(irn, str):
        return False
    return bool(IRN_REGEX.match(irn.strip()))


class IrpValidationResult(BaseModel):
    is_valid: bool
    irn: str
    seller_gstin: str | None = None
    doc_number: str | None = None
    status: str = "ACTIVE"  # ACTIVE, CANCELLED, NOT_FOUND
    message: str


class IRPClient(Protocol):
    async def verify_irn(
        self,
        irn: str,
        supplier_gstin: str | None = None,
        doc_number: str | None = None,
    ) -> IrpValidationResult:
        ...


class MockIRPClient:
    def __init__(self) -> None:
        self._registry: dict[str, dict] = {}

    def register_irn(
        self,
        irn: str,
        status: str = "ACTIVE",
        seller_gstin: str | None = None,
        doc_number: str | None = None,
    ) -> None:
        self._registry[irn.lower().strip()] = {
            "status": status,
            "seller_gstin": seller_gstin,
            "doc_number": doc_number,
        }

    async def verify_irn(
        self,
        irn: str,
        supplier_gstin: str | None = None,
        doc_number: str | None = None,
    ) -> IrpValidationResult:
        clean_irn = irn.lower().strip()
        if not validate_irn_format(clean_irn):
            return IrpValidationResult(
                is_valid=False,
                irn=clean_irn,
                status="INVALID_FORMAT",
                message="IRN format is invalid (must be 64-character hexadecimal SHA-256 string)",
            )

        if clean_irn in self._registry:
            entry = self._registry[clean_irn]
            if entry["status"] != "ACTIVE":
                return IrpValidationResult(
                    is_valid=False,
                    irn=clean_irn,
                    seller_gstin=entry.get("seller_gstin"),
                    doc_number=entry.get("doc_number"),
                    status=entry["status"],
                    message=f"IRN status is {entry['status']} on IRP portal",
                )
            return IrpValidationResult(
                is_valid=True,
                irn=clean_irn,
                seller_gstin=entry.get("seller_gstin", supplier_gstin),
                doc_number=entry.get("doc_number", doc_number),
                status="ACTIVE",
                message="IRN verified and active on IRP portal",
            )

        # Default mock behavior: valid format counts as active on mock portal
        return IrpValidationResult(
            is_valid=True,
            irn=clean_irn,
            seller_gstin=supplier_gstin,
            doc_number=doc_number,
            status="ACTIVE",
            message="IRN verified successfully against IRP registry",
        )

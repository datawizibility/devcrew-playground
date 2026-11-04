import re
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel

PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")

PAN_ENTITY_MAP = {
    "C": "COMPANY",
    "P": "INDIVIDUAL",
    "H": "HUF",
    "F": "FIRM",
    "A": "AOP",
    "T": "TRUST",
    "B": "BOI",
    "G": "GOVT",
    "J": "AJP",
    "L": "LOCAL_AUTHORITY",
}


def determine_entity_type_from_pan(pan: str | None) -> str:
    """Returns entity type based on 4th character of PAN."""
    if not pan or not isinstance(pan, str):
        return "UNKNOWN"
    clean = pan.strip().upper()
    if not PAN_REGEX.match(clean):
        return "UNKNOWN"
    return PAN_ENTITY_MAP.get(clean[3], "OTHER")


class TdsRateConfig(BaseModel):
    section_code: str
    new_section_code_2025: str | None = None
    nature_of_payment: str
    rate_individual: Decimal
    rate_company: Decimal
    threshold_amount: Decimal = Decimal("0.00")


DEFAULT_TDS_RATES: dict[str, TdsRateConfig] = {
    "194C": TdsRateConfig(
        section_code="194C",
        new_section_code_2025="393(1)(a)",
        nature_of_payment="Payment to Contractors",
        rate_individual=Decimal("1.00"),
        rate_company=Decimal("2.00"),
        threshold_amount=Decimal("30000.00"),
    ),
    "194J": TdsRateConfig(
        section_code="194J",
        new_section_code_2025="393(1)(b)",
        nature_of_payment="Fees for Professional or Technical Services",
        rate_individual=Decimal("10.00"),
        rate_company=Decimal("10.00"),
        threshold_amount=Decimal("30000.00"),
    ),
    "194J_TECH": TdsRateConfig(
        section_code="194J_TECH",
        new_section_code_2025="393(1)(b)",
        nature_of_payment="Fees for Technical Services (FTS)",
        rate_individual=Decimal("2.00"),
        rate_company=Decimal("2.00"),
        threshold_amount=Decimal("30000.00"),
    ),
    "194I_BUILDING": TdsRateConfig(
        section_code="194I_BUILDING",
        new_section_code_2025="393(1)(c)",
        nature_of_payment="Rent on Land, Building or Furniture",
        rate_individual=Decimal("10.00"),
        rate_company=Decimal("10.00"),
        threshold_amount=Decimal("240000.00"),
    ),
    "194I_PLANT": TdsRateConfig(
        section_code="194I_PLANT",
        new_section_code_2025="393(1)(c)",
        nature_of_payment="Rent on Plant and Machinery",
        rate_individual=Decimal("2.00"),
        rate_company=Decimal("2.00"),
        threshold_amount=Decimal("240000.00"),
    ),
    "194Q": TdsRateConfig(
        section_code="194Q",
        new_section_code_2025="393(1)(d)",
        nature_of_payment="Purchase of Goods exceeding ₹50 Lakhs",
        rate_individual=Decimal("0.10"),
        rate_company=Decimal("0.10"),
        threshold_amount=Decimal("5000000.00"),
    ),
    "SEC_393": TdsRateConfig(
        section_code="SEC_393",
        new_section_code_2025="393",
        nature_of_payment="Income Tax Act 2025 Consolidated AP Withholding",
        rate_individual=Decimal("2.00"),
        rate_company=Decimal("2.00"),
        threshold_amount=Decimal("50000.00"),
    ),
}


class TdsCalculationResult(BaseModel):
    section_code: str
    new_section_code_2025: str | None
    nature_of_payment: str
    taxable_amount: Decimal
    pan: str | None
    entity_type: str
    applicable_rate: Decimal
    tds_amount: Decimal
    net_payable_amount: Decimal
    is_lower_deduction_applied: bool = False
    lower_deduction_certificate: str | None = None
    message: str


def calculate_tds_deduction(
    taxable_amount: Decimal,
    section_code: str = "194C",
    pan: str | None = None,
    custom_rate_config: TdsRateConfig | None = None,
    lower_deduction_certificate: str | None = None,
    lower_deduction_rate: Decimal | None = None,
) -> TdsCalculationResult:
    """Calculates statutory TDS withholding amount based on section and vendor PAN."""
    clean_pan = pan.strip().upper() if pan else None
    entity_type = determine_entity_type_from_pan(clean_pan)

    # 1. Standard statutory rate configuration lookup
    rate_cfg = custom_rate_config or DEFAULT_TDS_RATES.get(
        section_code.upper(),
        DEFAULT_TDS_RATES["194C"],
    )

    # 2. Statutory threshold exemption check
    if rate_cfg.threshold_amount > Decimal("0.00") and taxable_amount < rate_cfg.threshold_amount:
        return TdsCalculationResult(
            section_code=rate_cfg.section_code,
            new_section_code_2025=rate_cfg.new_section_code_2025,
            nature_of_payment=rate_cfg.nature_of_payment,
            taxable_amount=taxable_amount,
            pan=clean_pan,
            entity_type=entity_type,
            applicable_rate=Decimal("0.00"),
            tds_amount=Decimal("0.00"),
            net_payable_amount=taxable_amount,
            message=(
                f"Statutory threshold exemption under Section {rate_cfg.section_code}: "
                f"Taxable amount ₹{taxable_amount} is below statutory threshold ₹{rate_cfg.threshold_amount}"
            ),
        )

    # 3. Higher deduction if PAN is absent (Section 206AA)
    if not clean_pan or entity_type == "UNKNOWN":
        higher_rate = Decimal("20.00")
        tds_amount = (taxable_amount * (higher_rate / Decimal(100))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return TdsCalculationResult(
            section_code=rate_cfg.section_code,
            new_section_code_2025="393_206AA",
            nature_of_payment="Deduction at higher rate for missing/invalid PAN",
            taxable_amount=taxable_amount,
            pan=clean_pan,
            entity_type="UNKNOWN",
            applicable_rate=higher_rate,
            tds_amount=tds_amount,
            net_payable_amount=taxable_amount - tds_amount,
            message="Section 206AA applied: 20% higher deduction due to missing or invalid PAN",
        )

    # 4. Lower deduction certificate under Section 197
    if lower_deduction_certificate and lower_deduction_rate is not None:
        tds_amount = (taxable_amount * (lower_deduction_rate / Decimal(100))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return TdsCalculationResult(
            section_code=rate_cfg.section_code,
            new_section_code_2025="393_197",
            nature_of_payment="Lower/Nil deduction certificate under Section 197",
            taxable_amount=taxable_amount,
            pan=clean_pan,
            entity_type=entity_type,
            applicable_rate=lower_deduction_rate,
            tds_amount=tds_amount,
            net_payable_amount=taxable_amount - tds_amount,
            is_lower_deduction_applied=True,
            lower_deduction_certificate=lower_deduction_certificate,
            message=f"Lower deduction certificate {lower_deduction_certificate} applied at {lower_deduction_rate}%",
        )

    # 5. Standard rate calculation based on entity type
    if entity_type in ("INDIVIDUAL", "HUF"):
        rate = rate_cfg.rate_individual
    else:
        rate = rate_cfg.rate_company

    tds_amount = (taxable_amount * (rate / Decimal(100))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return TdsCalculationResult(
        section_code=rate_cfg.section_code,
        new_section_code_2025=rate_cfg.new_section_code_2025,
        nature_of_payment=rate_cfg.nature_of_payment,
        taxable_amount=taxable_amount,
        pan=clean_pan,
        entity_type=entity_type,
        applicable_rate=rate,
        tds_amount=tds_amount,
        net_payable_amount=taxable_amount - tds_amount,
        message=f"TDS deducted under Section {rate_cfg.section_code} at {rate}% ({entity_type})",
    )

import datetime
from decimal import Decimal
import pytest

from app.services.compliance.msme import (
    calculate_msme_due_date,
    evaluate_msme_status,
)
from app.services.compliance.tds import (
    determine_entity_type_from_pan,
    calculate_tds_deduction,
    TdsRateConfig,
)


def test_msme_due_date_calculation():
    inv_date = datetime.date(2026, 11, 1)

    # With written agreement (max 45 days)
    due_45 = calculate_msme_due_date(inv_date, has_written_agreement=True, agreement_days=45)
    assert due_45 == datetime.date(2026, 12, 16)

    # With written agreement specifying 30 days (< 45 days cap)
    due_30 = calculate_msme_due_date(inv_date, has_written_agreement=True, agreement_days=30)
    assert due_30 == datetime.date(2026, 12, 1)

    # Without written agreement (statutory limit 15 days)
    due_15 = calculate_msme_due_date(inv_date, has_written_agreement=False)
    assert due_15 == datetime.date(2026, 11, 16)


def test_msme_status_evaluation_breach_and_countdown():
    inv_date = datetime.date(2026, 11, 1)

    # Evaluated at day 40 (5 days remaining -> warning)
    status_warn = evaluate_msme_status(
        invoice_date=inv_date,
        as_of_date=datetime.date(2026, 12, 11),
        has_written_agreement=True,
    )
    assert status_warn.is_breached is False
    assert status_warn.is_warning is True
    assert status_warn.days_remaining == 5

    # Evaluated at day 50 (breached)
    status_breached = evaluate_msme_status(
        invoice_date=inv_date,
        as_of_date=datetime.date(2026, 12, 21),
        has_written_agreement=True,
    )
    assert status_breached.is_breached is True
    assert status_breached.days_remaining == -5


def test_pan_entity_type_detection():
    # 4th character determines entity
    assert determine_entity_type_from_pan("AAACA1234A") == "COMPANY"  # 'C'
    assert determine_entity_type_from_pan("AAAPA1234F") == "INDIVIDUAL"  # 'P'
    assert determine_entity_type_from_pan("AABHA1234H") == "HUF"  # 'H'
    assert determine_entity_type_from_pan("AABFA1234F") == "FIRM"  # 'F'
    assert determine_entity_type_from_pan(None) == "UNKNOWN"
    assert determine_entity_type_from_pan("INVALID") == "UNKNOWN"


def test_tds_calculation_section_194c():
    # Contractor payment for Company (2%)
    res_company = calculate_tds_deduction(
        taxable_amount=Decimal("100000.00"),
        section_code="194C",
        pan="AAACA1234A",  # Company
    )
    assert res_company.applicable_rate == Decimal("2.00")
    assert res_company.tds_amount == Decimal("2000.00")
    assert res_company.net_payable_amount == Decimal("98000.00")

    # Contractor payment for Individual (1%)
    res_ind = calculate_tds_deduction(
        taxable_amount=Decimal("100000.00"),
        section_code="194C",
        pan="AAAPA1234F",  # Individual
    )
    assert res_ind.applicable_rate == Decimal("1.00")
    assert res_ind.tds_amount == Decimal("1000.00")
    assert res_ind.net_payable_amount == Decimal("99000.00")


def test_tds_higher_rate_section_206aa_when_no_pan():
    # Missing PAN triggers 20% minimum rate under Sec 206AA
    res = calculate_tds_deduction(
        taxable_amount=Decimal("100000.00"),
        section_code="194C",
        pan=None,
    )
    assert res.applicable_rate == Decimal("20.00")
    assert res.tds_amount == Decimal("20000.00")
    assert "206AA" in res.message


def test_tds_lower_deduction_certificate():
    # Lower deduction certificate applied
    res = calculate_tds_deduction(
        taxable_amount=Decimal("100000.00"),
        section_code="194J",
        pan="AAACA1234A",
        lower_deduction_certificate="CERT-197-2026",
        lower_deduction_rate=Decimal("1.50"),
    )
    assert res.applicable_rate == Decimal("1.50")
    assert res.tds_amount == Decimal("1500.00")
    assert res.is_lower_deduction_applied is True

import datetime
import uuid
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Invoice, InvoiceLine, Vendor
from app.models.compliance import ComplianceResult, TdsRateTable, ValidationRuleConfig
from app.services.audit import record_audit
from app.services.compliance.gstn import (
    GSTNClient,
    MockGSTNClient,
    is_valid_gstin_checksum,
    validate_gstin_format,
    verify_gst_tax_type,
)
from app.services.compliance.irp import IRPClient, MockIRPClient, validate_irn_format
from app.services.compliance.msme import evaluate_msme_status
from app.services.compliance.tds import TdsRateConfig, calculate_tds_deduction


def resolve_recipient_gstin(invoice: Invoice) -> str | None:
    """Extracts recipient/buyer GSTIN across OCR extraction, e-invoice, and metadata payloads."""
    meta = invoice.raw_metadata or {}
    # 1. Direct metadata keys
    gstin = meta.get("recipient_gstin") or meta.get("buyer_gstin")
    if gstin and isinstance(gstin, str):
        return gstin.strip().upper()

    # 2. E-invoice standard BuyerDtls
    buyer_dtls = meta.get("BuyerDtls")
    if isinstance(buyer_dtls, dict):
        bgstin = buyer_dtls.get("Gstin") or buyer_dtls.get("gstin")
        if bgstin and isinstance(bgstin, str):
            return bgstin.strip().upper()

    # 3. Document OCR extraction payload (header.buyer_gstin.value)
    header = meta.get("header")
    if isinstance(header, dict):
        bgstin_obj = header.get("buyer_gstin")
        if isinstance(bgstin_obj, dict):
            bgstin = bgstin_obj.get("value")
            if bgstin and isinstance(bgstin, str):
                return bgstin.strip().upper()

    return None


async def run_compliance_gate(
    session: AsyncSession,
    invoice_id: uuid.UUID,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
    gstn_client: GSTNClient | None = None,
    irp_client: IRPClient | None = None,
) -> list[ComplianceResult]:
    """
    Executes statutory India compliance checks for the given invoice.
    Evaluates GSTN status, tax type routing, IRP e-invoice validity, MSME 43B(h), and TDS withholding.
    Transitions invoice status to 'compliance_passed' or 'compliance_failed'.
    """
    if gstn_client is None:
        if settings.environment not in ("dev", "test"):
            raise RuntimeError("Live GSTNClient configuration required in production environment.")
        gstn_client = MockGSTNClient()
    if irp_client is None:
        if settings.environment not in ("dev", "test"):
            raise RuntimeError("Live IRPClient configuration required in production environment.")
        irp_client = MockIRPClient()

    # Load invoice
    invoice = await session.get(Invoice, invoice_id)
    if not invoice or invoice.tenant_id != tenant_id:
        raise ValueError(f"Invoice {invoice_id} not found for tenant {tenant_id}")

    # Explicitly load lines to avoid lazy load / missing greenlet issues
    lines_stmt = select(InvoiceLine).where(
        InvoiceLine.invoice_id == invoice_id,
        InvoiceLine.tenant_id == tenant_id,
    )
    invoice_lines = (await session.execute(lines_stmt)).scalars().all()

    # Load vendor if linked
    vendor = await session.get(Vendor, invoice.vendor_id) if invoice.vendor_id else None

    # Load custom tenant rule configurations
    rule_cfgs = (
        (await session.execute(select(ValidationRuleConfig).where(ValidationRuleConfig.tenant_id == tenant_id)))
        .scalars()
        .all()
    )
    cfg_map = {r.rule_code: r for r in rule_cfgs}

    # Delete existing compliance results for clean idempotent rerun
    await session.execute(
        delete(ComplianceResult).where(
            ComplianceResult.tenant_id == tenant_id,
            ComplianceResult.invoice_id == invoice_id,
        )
    )

    results: list[ComplianceResult] = []

    # ---------------------------------------------------------
    # 1. GSTIN Validation & GSTN Live Status
    # ---------------------------------------------------------
    rule_gstin_fmt = cfg_map.get("GSTIN_FORMAT")
    if not rule_gstin_fmt or rule_gstin_fmt.is_enabled:
        severity = rule_gstin_fmt.severity if rule_gstin_fmt else "BLOCK"
        if not vendor or not vendor.gstin:
            results.append(
                ComplianceResult(
                    tenant_id=tenant_id,
                    invoice_id=invoice_id,
                    check_code="GSTIN_FORMAT",
                    status="FAIL",
                    severity=severity,
                    message="Vendor has no GSTIN registered",
                    evidence={"vendor_id": str(invoice.vendor_id) if invoice.vendor_id else None},
                )
            )
        else:
            fmt_ok = validate_gstin_format(vendor.gstin)
            chk_ok = is_valid_gstin_checksum(vendor.gstin)
            if not fmt_ok or not chk_ok:
                results.append(
                    ComplianceResult(
                        tenant_id=tenant_id,
                        invoice_id=invoice_id,
                        check_code="GSTIN_FORMAT",
                        status="FAIL",
                        severity=severity,
                        message=f"GSTIN {vendor.gstin} failed checksum or format validation",
                        evidence={"gstin": vendor.gstin, "format_ok": fmt_ok, "checksum_ok": chk_ok},
                    )
                )
            else:
                results.append(
                    ComplianceResult(
                        tenant_id=tenant_id,
                        invoice_id=invoice_id,
                        check_code="GSTIN_FORMAT",
                        status="PASS",
                        severity=severity,
                        message=f"GSTIN {vendor.gstin} format and checksum verified",
                        evidence={"gstin": vendor.gstin},
                    )
                )

    rule_gstin_status = cfg_map.get("GSTIN_STATUS")
    if (not rule_gstin_status or rule_gstin_status.is_enabled) and vendor and vendor.gstin:
        severity = rule_gstin_status.severity if rule_gstin_status else "BLOCK"
        gstn_res = await gstn_client.verify_gstin(vendor.gstin)
        is_mock = isinstance(gstn_client, MockGSTNClient)
        verification_src = "mock_sandbox" if is_mock else "live_gstn_portal"
        evidence_dict = {**gstn_res.model_dump(), "verification_source": verification_src}
        if not gstn_res.is_active:
            results.append(
                ComplianceResult(
                    tenant_id=tenant_id,
                    invoice_id=invoice_id,
                    check_code="GSTIN_STATUS",
                    status="FAIL",
                    severity=severity,
                    message=f"Vendor GSTIN {vendor.gstin} is {gstn_res.status} ({'Simulated Sandbox' if is_mock else 'GSTN portal'})",
                    evidence=evidence_dict,
                )
            )
        else:
            results.append(
                ComplianceResult(
                    tenant_id=tenant_id,
                    invoice_id=invoice_id,
                    check_code="GSTIN_STATUS",
                    status="PASS",
                    severity=severity,
                    message=f"Vendor GSTIN {vendor.gstin} format valid ({'Simulated Sandbox Check' if is_mock else f'verified ACTIVE on GSTN ({gstn_res.taxpayer_type})'})",
                    evidence=evidence_dict,
                )
            )

    # ---------------------------------------------------------
    # 2. Place of Supply & Tax Type Routing (CGST+SGST vs IGST)
    # ---------------------------------------------------------
    rule_pos = cfg_map.get("POS_TAX_TYPE")
    if not rule_pos or rule_pos.is_enabled:
        severity = rule_pos.severity if rule_pos else "BLOCK"
        recipient_gstin = resolve_recipient_gstin(invoice)
        supplier_gstin = vendor.gstin if vendor else None

        if supplier_gstin and recipient_gstin:
            tot_cgst = sum((line.cgst_amount or Decimal("0.00")) for line in invoice_lines)
            tot_sgst = sum((line.sgst_amount or Decimal("0.00")) for line in invoice_lines)
            tot_igst = sum((line.igst_amount or Decimal("0.00")) for line in invoice_lines)

            tax_check = verify_gst_tax_type(
                supplier_gstin=supplier_gstin,
                recipient_gstin=recipient_gstin,
                cgst=tot_cgst,
                sgst=tot_sgst,
                igst=tot_igst,
            )

            results.append(
                ComplianceResult(
                    tenant_id=tenant_id,
                    invoice_id=invoice_id,
                    check_code="POS_TAX_TYPE",
                    status="PASS" if tax_check.is_valid else "FAIL",
                    severity=severity,
                    message=tax_check.message,
                    evidence={
                        "supplier_gstin": supplier_gstin,
                        "recipient_gstin": recipient_gstin,
                        "tax_type": tax_check.tax_type,
                        "cgst": str(tot_cgst),
                        "sgst": str(tot_sgst),
                        "igst": str(tot_igst),
                    },
                )
            )

    # ---------------------------------------------------------
    # 3. IRP e-Invoice Validity
    # ---------------------------------------------------------
    rule_irn = cfg_map.get("IRN_VALIDATION")
    if not rule_irn or rule_irn.is_enabled:
        severity = rule_irn.severity if rule_irn else "BLOCK"
        if invoice.is_e_invoice or invoice.irn:
            if not invoice.irn or not validate_irn_format(invoice.irn):
                results.append(
                    ComplianceResult(
                        tenant_id=tenant_id,
                        invoice_id=invoice_id,
                        check_code="IRN_VALIDATION",
                        status="FAIL",
                        severity=severity,
                        message="Missing or invalid IRN format on e-invoice",
                        evidence={"irn": invoice.irn},
                    )
                )
            else:
                irp_res = await irp_client.verify_irn(
                    irn=invoice.irn,
                    supplier_gstin=vendor.gstin if vendor else None,
                    doc_number=invoice.invoice_number,
                )
                is_mock = isinstance(irp_client, MockIRPClient)
                verification_src = "mock_sandbox" if is_mock else "live_irp_portal"
                evidence_dict = {**irp_res.model_dump(), "verification_source": verification_src}
                results.append(
                    ComplianceResult(
                        tenant_id=tenant_id,
                        invoice_id=invoice_id,
                        check_code="IRN_VALIDATION",
                        status="PASS" if irp_res.is_valid else "FAIL",
                        severity=severity,
                        message=irp_res.message
                        if not is_mock
                        else "IRN format and checksum verified (Simulated Sandbox Check)",
                        evidence=evidence_dict,
                    )
                )

    # ---------------------------------------------------------
    # 4. MSME Section 43B(h) Deduction Protection
    # ---------------------------------------------------------
    rule_msme = cfg_map.get("MSME_43BH")
    if not rule_msme or rule_msme.is_enabled:
        severity = rule_msme.severity if rule_msme else "BLOCK"
        if vendor and (vendor.is_msme or vendor.udyam_number):
            inv_date = invoice.invoice_date or datetime.date.today()
            meta = invoice.raw_metadata or {}
            params = rule_msme.parameters if rule_msme and rule_msme.parameters else {}
            has_agr = meta.get("has_written_agreement", params.get("has_written_agreement", False))
            agr_days = meta.get("agreement_days", params.get("agreement_days", 45))
            msme_res = evaluate_msme_status(
                invoice_date=inv_date,
                has_written_agreement=bool(has_agr),
                agreement_days=int(agr_days),
            )

            if msme_res.is_breached:
                results.append(
                    ComplianceResult(
                        tenant_id=tenant_id,
                        invoice_id=invoice_id,
                        check_code="MSME_43BH",
                        status="FAIL",
                        severity=severity,
                        message=msme_res.message,
                        evidence=msme_res.model_dump(mode="json"),
                    )
                )
            elif msme_res.is_warning:
                results.append(
                    ComplianceResult(
                        tenant_id=tenant_id,
                        invoice_id=invoice_id,
                        check_code="MSME_43BH",
                        status="WARN",
                        severity="WARN",
                        message=msme_res.message,
                        evidence=msme_res.model_dump(mode="json"),
                    )
                )
            else:
                results.append(
                    ComplianceResult(
                        tenant_id=tenant_id,
                        invoice_id=invoice_id,
                        check_code="MSME_43BH",
                        status="PASS",
                        severity=severity,
                        message=msme_res.message,
                        evidence=msme_res.model_dump(mode="json"),
                    )
                )

    # ---------------------------------------------------------
    # 5. Statutory TDS Calculation & PAN Verification
    # ---------------------------------------------------------
    rule_tds = cfg_map.get("TDS_APPLICABILITY")
    if not rule_tds or rule_tds.is_enabled:
        severity = rule_tds.severity if rule_tds else "WARN"
        taxable_amt = invoice.taxable_amount or Decimal("0.00")
        pan = vendor.pan if vendor else None

        # Resolve TDS section from metadata, rule configuration, or default 194C
        meta = invoice.raw_metadata or {}
        tds_rule_params = rule_tds.parameters if rule_tds else {}
        target_section = (
            str(meta.get("tds_section") or meta.get("section_code") or tds_rule_params.get("default_section") or "194C")
            .upper()
            .strip()
        )

        # Query tenant-specific TdsRateTable
        tds_rate_row = (
            (
                await session.execute(
                    select(TdsRateTable).where(
                        TdsRateTable.tenant_id == tenant_id,
                        TdsRateTable.section_code == target_section,
                    )
                )
            )
            .scalars()
            .first()
        )

        custom_rate_cfg = None
        if tds_rate_row:
            custom_rate_cfg = TdsRateConfig(
                section_code=tds_rate_row.section_code,
                new_section_code_2025=tds_rate_row.new_section_code_2025,
                nature_of_payment=tds_rate_row.nature_of_payment,
                rate_individual=tds_rate_row.rate_individual,
                rate_company=tds_rate_row.rate_company,
                threshold_amount=tds_rate_row.threshold_amount,
            )

        tds_calc = calculate_tds_deduction(
            taxable_amount=taxable_amt,
            section_code=target_section,
            pan=pan,
            custom_rate_config=custom_rate_cfg,
        )

        has_missing_pan = pan is None or tds_calc.entity_type == "UNKNOWN"
        results.append(
            ComplianceResult(
                tenant_id=tenant_id,
                invoice_id=invoice_id,
                check_code="TDS_APPLICABILITY",
                status="WARN" if has_missing_pan else "PASS",
                severity=severity,
                message=tds_calc.message,
                evidence=tds_calc.model_dump(mode="json"),
            )
        )

    # Persist all compliance results
    session.add_all(results)
    await session.flush()

    # Determine gate pass/fail outcome
    has_blocker_failure = any(r.status == "FAIL" and r.severity == "BLOCK" for r in results)

    # State machine precondition guard: do not regress terminal, approved, or pending_approval statuses backward
    if invoice.status not in ("pending_approval", "approved", "posted", "rejected"):
        if has_blocker_failure:
            invoice.status = "compliance_failed"
        else:
            invoice.status = "compliance_passed"

    await session.flush()

    # Record audit event
    await record_audit(
        session=session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="invoice.compliance_checked",
        entity_type="invoice",
        entity_id=invoice.id,
        payload={
            "outcome": invoice.status,
            "results_count": len(results),
            "blockers_count": sum(1 for r in results if r.status == "FAIL" and r.severity == "BLOCK"),
            "warnings_count": sum(1 for r in results if r.status == "WARN"),
        },
    )

    return results

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict

from app.models.invoice import InvoiceLine
from app.models.matching import GoodsReceiptLine, PurchaseOrderLine


class ToleranceRule(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    price_tolerance_pct: Decimal = Decimal("2.00")
    quantity_tolerance_pct: Decimal = Decimal("0.00")
    amount_tolerance_abs: Decimal = Decimal("50.00")


class LineMatchResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    line_number: int
    item_description: str
    matched_po_line_number: int | None = None
    matched_grn_line_number: int | None = None
    status: str = "MATCHED"  # MATCHED, VARIANCE, UNMATCHED
    variance_types: list[str] = []
    invoiced_price: Decimal = Decimal("0.00")
    po_price: Decimal | None = None
    price_variance: Decimal = Decimal("0.00")
    invoiced_qty: Decimal = Decimal("0.00")
    po_qty: Decimal | None = None
    accepted_qty: Decimal | None = None
    quantity_variance: Decimal = Decimal("0.00")
    tax_variance: Decimal = Decimal("0.00")
    variance_amount: Decimal = Decimal("0.00")
    message: str = "Line item matched within tolerance"


class OverallMatchResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    match_type: str  # 2_WAY, 3_WAY, NON_PO
    status: str  # MATCHED, VARIANCE, UNMATCHED
    is_matched: bool
    total_price_variance: Decimal = Decimal("0.00")
    total_quantity_variance: Decimal = Decimal("0.00")
    total_tax_variance: Decimal = Decimal("0.00")
    total_variance_amount: Decimal = Decimal("0.00")
    line_results: list[LineMatchResult] = []


def _find_matching_po_line(
    inv_line: InvoiceLine,
    po_lines: Sequence[PurchaseOrderLine],
) -> PurchaseOrderLine | None:
    """Finds best matching PO line using item code, HSN code, or description/line number."""
    # 1. Exact match by item_code if present on both
    if hasattr(inv_line, "hsn_code") and inv_line.hsn_code:
        for po in po_lines:
            if po.hsn_code and po.hsn_code.strip() == inv_line.hsn_code.strip():
                return po

    # 2. Line number fallback if count matches
    for po in po_lines:
        if po.line_number == inv_line.line_number:
            return po

    # 3. Simple text similarity or first available
    inv_desc_words = set(inv_line.item_description.lower().split())
    for po in po_lines:
        po_words = set(po.item_description.lower().split())
        if inv_desc_words & po_words:
            return po

    return po_lines[0] if po_lines else None


def _find_matching_grn_lines(
    po_line: PurchaseOrderLine | None,
    grn_lines: Sequence[GoodsReceiptLine],
) -> list[GoodsReceiptLine]:
    """Finds corresponding GRN lines for a given PO line."""
    if not po_line or not grn_lines:
        return []
    matches = [g for g in grn_lines if g.po_line_id == po_line.id or g.line_number == po_line.line_number]
    if not matches and grn_lines:
        # Fallback by item description word overlap
        po_words = set(po_line.item_description.lower().split())
        matches = [g for g in grn_lines if set(g.item_description.lower().split()) & po_words]
    return matches or [grn_lines[0]]


def perform_2way_match(
    invoice_lines: Sequence[InvoiceLine],
    po_lines: Sequence[PurchaseOrderLine],
    tolerance: ToleranceRule,
) -> OverallMatchResult:
    """Performs 2-Way Line-Level Matching between Invoice and Purchase Order."""
    line_results: list[LineMatchResult] = []
    tot_price_var = Decimal("0.00")
    tot_qty_var = Decimal("0.00")
    tot_tax_var = Decimal("0.00")
    tot_var_amt = Decimal("0.00")

    has_variance = False
    has_unmatched = False

    for inv_line in invoice_lines:
        po_line = _find_matching_po_line(inv_line, po_lines)
        if not po_line:
            has_unmatched = True
            line_results.append(
                LineMatchResult(
                    line_number=inv_line.line_number,
                    item_description=inv_line.item_description,
                    status="UNMATCHED",
                    variance_types=["UNMATCHED_LINE"],
                    invoiced_price=inv_line.unit_price or Decimal("0.00"),
                    invoiced_qty=inv_line.quantity or Decimal("0.00"),
                    message=f"No matching PO line found for item '{inv_line.item_description}'",
                )
            )
            continue

        inv_price = inv_line.unit_price or Decimal("0.00")
        po_price = po_line.unit_price
        inv_qty = inv_line.quantity or Decimal("0.00")
        po_qty = po_line.quantity

        price_diff = inv_price - po_price
        qty_diff = inv_qty - po_qty

        variance_types: list[str] = []

        # Check Price Tolerance
        price_pct = (abs(price_diff) / po_price * Decimal(100)) if po_price > 0 else Decimal("0.00")
        price_var_amt = (price_diff * inv_qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if (
            price_diff > 0
            and price_pct > tolerance.price_tolerance_pct
            and price_var_amt > tolerance.amount_tolerance_abs
        ):
            variance_types.append("PRICE_VARIANCE")
            tot_price_var += price_diff
            tot_var_amt += price_var_amt

        # Check Quantity Tolerance
        qty_pct = (abs(qty_diff) / po_qty * Decimal(100)) if po_qty > 0 else Decimal("0.00")
        if qty_diff > 0 and qty_pct > tolerance.quantity_tolerance_pct:
            variance_types.append("QUANTITY_VARIANCE")
            tot_qty_var += qty_diff

        # Check Tax Rate
        if (
            po_line.tax_rate is not None
            and inv_line.tax_rate is not None
            and abs(inv_line.tax_rate - po_line.tax_rate) > Decimal("0.01")
        ):
            variance_types.append("TAX_VARIANCE")
            tot_tax_var += abs(
                (inv_line.taxable_amount or Decimal(0)) * (inv_line.tax_rate - po_line.tax_rate) / Decimal(100)
            )

        status = "VARIANCE" if variance_types else "MATCHED"
        if status == "VARIANCE":
            has_variance = True

        msg = f"Variances detected: {', '.join(variance_types)}" if variance_types else "Line matched within tolerance"

        line_results.append(
            LineMatchResult(
                line_number=inv_line.line_number,
                item_description=inv_line.item_description,
                matched_po_line_number=po_line.line_number,
                status=status,
                variance_types=variance_types,
                invoiced_price=inv_price,
                po_price=po_price,
                price_variance=price_diff if price_diff > 0 else Decimal("0.00"),
                invoiced_qty=inv_qty,
                po_qty=po_qty,
                quantity_variance=qty_diff if qty_diff > 0 else Decimal("0.00"),
                tax_variance=Decimal("0.00"),
                variance_amount=price_var_amt if price_var_amt > 0 else Decimal("0.00"),
                message=msg,
            )
        )

    overall_status = "UNMATCHED" if has_unmatched else ("VARIANCE" if has_variance else "MATCHED")
    is_matched = overall_status == "MATCHED"

    return OverallMatchResult(
        match_type="2_WAY",
        status=overall_status,
        is_matched=is_matched,
        total_price_variance=tot_price_var,
        total_quantity_variance=tot_qty_var,
        total_tax_variance=tot_tax_var,
        total_variance_amount=tot_var_amt,
        line_results=line_results,
    )


def perform_3way_match(
    invoice_lines: Sequence[InvoiceLine],
    po_lines: Sequence[PurchaseOrderLine],
    grn_lines: Sequence[GoodsReceiptLine],
    tolerance: ToleranceRule,
) -> OverallMatchResult:
    """Performs 3-Way Line-Level Matching between Invoice, PO, and Goods Receipts (GRN)."""
    # Start with 2-way base check
    res_2way = perform_2way_match(invoice_lines, po_lines, tolerance)
    updated_lines: list[LineMatchResult] = []
    has_variance = False

    tot_var_amt = res_2way.total_variance_amount
    tot_qty_var = res_2way.total_quantity_variance

    for line_res in res_2way.line_results:
        po_line = (
            next((p for p in po_lines if p.line_number == line_res.matched_po_line_number), None)
            if line_res.matched_po_line_number
            else None
        )

        matching_grn = _find_matching_grn_lines(po_line, grn_lines)
        tot_accepted = sum(g.quantity_accepted for g in matching_grn)

        line_res.accepted_qty = tot_accepted
        line_res.matched_grn_line_number = matching_grn[0].line_number if matching_grn else None

        inv_qty = line_res.invoiced_qty
        if inv_qty > tot_accepted:
            shortage = inv_qty - tot_accepted
            line_res.variance_types.append("UNRECEIVED_GOODS")
            line_res.quantity_variance = shortage
            tot_qty_var += shortage
            line_res.status = "VARIANCE"
            has_variance = True
            line_res.message = (
                f"Invoiced quantity ({inv_qty}) exceeds GRN accepted quantity ({tot_accepted}) by {shortage}"
            )

        if line_res.status == "VARIANCE":
            has_variance = True

        updated_lines.append(line_res)

    overall_status = "VARIANCE" if has_variance or not res_2way.is_matched else "MATCHED"

    return OverallMatchResult(
        match_type="3_WAY",
        status=overall_status,
        is_matched=overall_status == "MATCHED",
        total_price_variance=res_2way.total_price_variance,
        total_quantity_variance=tot_qty_var,
        total_tax_variance=res_2way.total_tax_variance,
        total_variance_amount=tot_var_amt,
        line_results=updated_lines,
    )

import datetime

from pydantic import BaseModel


class MsmeStatusResult(BaseModel):
    is_msme: bool = True
    has_written_agreement: bool
    days_allowed: int
    invoice_date: datetime.date
    due_date: datetime.date
    as_of_date: datetime.date
    days_remaining: int
    is_breached: bool
    is_warning: bool
    message: str


def calculate_msme_due_date(
    invoice_date: datetime.date,
    has_written_agreement: bool = False,
    agreement_days: int = 45,
) -> datetime.date:
    """
    Calculates MSME payment due date under Section 15 of MSMED Act 2006 & Section 43B(h).
    - If no written agreement: exactly 15 days (the statutory "appointed day").
    - If written agreement exists: agreed days capped strictly at 45 days.
    """
    if not has_written_agreement:
        allowed = 15
    else:
        allowed = min(agreement_days, 45)

    return invoice_date + datetime.timedelta(days=allowed)


def evaluate_msme_status(
    invoice_date: datetime.date,
    as_of_date: datetime.date | None = None,
    has_written_agreement: bool = False,
    agreement_days: int = 45,
    warning_threshold_days: int = 7,
) -> MsmeStatusResult:
    """Evaluates payment deadline and countdown for Section 43B(h) compliance."""
    if as_of_date is None:
        as_of_date = datetime.date.today()

    due_date = calculate_msme_due_date(
        invoice_date=invoice_date,
        has_written_agreement=has_written_agreement,
        agreement_days=agreement_days,
    )

    allowed_days = 15 if not has_written_agreement else min(agreement_days, 45)
    days_remaining = (due_date - as_of_date).days
    is_breached = days_remaining < 0
    is_warning = not is_breached and days_remaining <= warning_threshold_days

    if is_breached:
        message = (
            f"MSME Section 43B(h) payment deadline BREACHED by {abs(days_remaining)} days. "
            f"Due date was {due_date.isoformat()}. Tax deduction will be disallowed for this financial year if unpaid."
        )
    elif is_warning:
        message = f"MSME Section 43B(h) payment warning: Only {days_remaining} days remaining before due date {due_date.isoformat()}."
    else:
        message = (
            f"MSME payment within statutory limits. Due on {due_date.isoformat()} ({days_remaining} days remaining)."
        )

    return MsmeStatusResult(
        is_msme=True,
        has_written_agreement=has_written_agreement,
        days_allowed=allowed_days,
        invoice_date=invoice_date,
        due_date=due_date,
        as_of_date=as_of_date,
        days_remaining=days_remaining,
        is_breached=is_breached,
        is_warning=is_warning,
        message=message,
    )

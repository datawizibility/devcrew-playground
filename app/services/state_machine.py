"""
Invoice State Machine & Transition Engine.

Enforces unambiguous, deterministic state progression across the AP lifecycle.
Guards against illegal regressions (e.g. re-running compliance or extraction
on an invoice that is pending_approval, approved, or posted).
"""

TERMINAL_STATUSES = {"posted", "rejected"}
LOCKED_STATUSES = {"pending_approval", "approved", "posted", "rejected"}

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "intake": {"extracted", "needs_review", "rejected"},
    "extracted": {"compliance_passed", "compliance_failed", "needs_review", "rejected"},
    "needs_review": {"extracted", "compliance_passed", "compliance_failed", "rejected"},
    "compliance_passed": {"matched", "matching_failed", "pending_approval", "compliance_failed", "rejected"},
    "compliance_failed": {"compliance_passed", "rejected"},
    "matched": {"pending_approval", "rejected"},
    "matching_failed": {"matched", "pending_approval", "rejected"},
    "pending_approval": {"approved", "rejected"},
    "approved": {"posted", "posted_pending", "rejected"},
    "posted_pending": {"posted", "rejected"},
    "posted": set(),
    "rejected": set(),
}


def can_transition(current_status: str, target_status: str) -> bool:
    """Checks if a transition from current_status to target_status is valid."""
    if current_status == target_status:
        return True
    allowed = ALLOWED_TRANSITIONS.get(current_status, set())
    return target_status in allowed


def assert_can_transition(current_status: str, target_status: str) -> None:
    """Raises ValueError if the transition is prohibited."""
    if not can_transition(current_status, target_status):
        raise ValueError(
            f"Illegal invoice state transition: Cannot transition invoice from '{current_status}' to '{target_status}'."
        )

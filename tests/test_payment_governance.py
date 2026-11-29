"""Tests for Payment Governance Engine (LangAlpha Pattern)."""

import pytest
from app.services.workflow.payment_governance import (
    PaymentGovernanceEngine,
    AttemptState,
)


def test_payment_governance_happy_path():
    engine = PaymentGovernanceEngine()
    attempt = engine.create_attempt(
        tenant_id="tenant-123",
        action_type="VENDOR_PAYMENT",
        amount=150000.0,
        currency="INR",
        beneficiary="Apex Cloud Services Pvt Ltd",
        details={"invoice_id": "INV-2026-091", "tds_deducted": 3000.0},
        actor_id="agent-ap-bot",
    )

    assert attempt["state"] == AttemptState.PENDING
    assert attempt["grant_id"] is None

    # Human approval
    approved = engine.submit_verdict(
        attempt_id=attempt["attempt_id"],
        approved=True,
        approver_id="cfo-amit",
        reason="Invoice 3-way match verified",
    )
    assert approved["state"] == AttemptState.APPROVED
    assert approved["grant_id"] is not None

    # Consume single-use grant
    receipt = engine.consume_grant_and_execute(
        attempt_id=attempt["attempt_id"],
        grant_id=approved["grant_id"],
        executor_id="system-banking-gateway",
    )
    assert receipt.status == "EXECUTED"
    assert receipt.attempt_id == attempt["attempt_id"]
    assert receipt.metadata["amount"] == 150000.0


def test_payment_governance_prevents_replay():
    engine = PaymentGovernanceEngine()
    attempt = engine.create_attempt(
        tenant_id="tenant-123",
        action_type="BANK_TRANSFER",
        amount=50000.0,
        currency="INR",
        beneficiary="Reliable Stationery",
        details={"voucher_no": "VCH-001"},
        actor_id="agent-ap-bot",
    )

    approved = engine.submit_verdict(
        attempt_id=attempt["attempt_id"],
        approved=True,
        approver_id="officer-1",
    )
    grant_id = approved["grant_id"]

    # First execution succeeds
    engine.consume_grant_and_execute(attempt["attempt_id"], grant_id, "gateway")

    # Second execution must fail (anti-replay)
    with pytest.raises(ValueError, match="cannot be executed|Replay attack detected"):
        engine.consume_grant_and_execute(attempt["attempt_id"], grant_id, "gateway")


def test_payment_governance_refusal():
    engine = PaymentGovernanceEngine()
    attempt = engine.create_attempt(
        tenant_id="tenant-123",
        action_type="VENDOR_PAYMENT",
        amount=250000.0,
        currency="INR",
        beneficiary="Unverified Vendor",
        details={"risk_flag": "MSME Overdue"},
        actor_id="agent-ap-bot",
    )

    # Refuse attempt
    refused = engine.submit_verdict(
        attempt_id=attempt["attempt_id"],
        approved=False,
        approver_id="cfo-amit",
        reason="Vendor bank details mismatch",
    )
    assert refused["state"] == AttemptState.REFUSED
    assert refused["grant_id"] is None

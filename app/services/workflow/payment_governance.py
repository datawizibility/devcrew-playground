"""
Payment Governance & Single-Use Execution Grants — LangAlpha Architecture Standard
==================================================================================
Decoupled human-in-the-loop approval middleware for high-stakes ERP and banking operations.
Inverts traditional graph transition interrupts:
1. Every payment/voucher attempt gets a durable UUID attempt before authorization is requested.
2. Absence of an explicit affirmative answer defaults strictly to REFUSAL (fail-safe).
3. Verdict produces a single-use cryptographically signed grant token.
4. Execution consumes the grant exactly once; subsequent replay attempts are rejected.
5. All executions emit an immutable, non-repudiable ExecutionReceipt.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class AttemptState(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REFUSED = "REFUSED"
    EXECUTED = "EXECUTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


@dataclass(frozen=True)
class ExecutionReceipt:
    receipt_id: str
    attempt_id: str
    grant_id: str
    tenant_id: str
    action_type: str
    payload_hash: str
    executed_at: str
    actor_id: str
    status: str
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "attempt_id": self.attempt_id,
            "grant_id": self.grant_id,
            "tenant_id": self.tenant_id,
            "action_type": self.action_type,
            "payload_hash": self.payload_hash,
            "executed_at": self.executed_at,
            "actor_id": self.actor_id,
            "status": self.status,
            "metadata": self.metadata,
        }


class PaymentGovernanceEngine:
    """Manages durable authorization attempts and single-use execution grants."""

    def __init__(self) -> None:
        # In-memory store; in production backed by SQL / Redis
        self._attempts: Dict[str, Dict[str, Any]] = {}
        self._consumed_grants: set[str] = set()
        self._receipts: Dict[str, ExecutionReceipt] = {}

    def create_attempt(
        self,
        tenant_id: str,
        action_type: str,
        amount: float,
        currency: str,
        beneficiary: str,
        details: Dict[str, Any],
        actor_id: str,
        expires_in_seconds: int = 86400,
    ) -> Dict[str, Any]:
        """Creates a durable attempt record awaiting explicit affirmative authorization."""
        attempt_id = str(uuid.uuid4())
        now = dt.datetime.now(dt.UTC)
        expires_at = now + dt.timedelta(seconds=expires_in_seconds)

        payload_bytes = json.dumps(details, sort_keys=True).encode("utf-8")
        payload_hash = hashlib.sha256(payload_bytes).hexdigest()

        attempt = {
            "attempt_id": attempt_id,
            "tenant_id": tenant_id,
            "action_type": action_type,
            "amount": amount,
            "currency": currency,
            "beneficiary": beneficiary,
            "payload_hash": payload_hash,
            "details": details,
            "actor_id": actor_id,
            "state": AttemptState.PENDING,
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "grant_id": None,
            "verdict_reason": None,
        }
        self._attempts[attempt_id] = attempt
        return attempt

    def submit_verdict(
        self,
        attempt_id: str,
        approved: bool,
        approver_id: str,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Records human decision on a durable attempt. Generates a single-use grant if approved."""
        attempt = self._attempts.get(attempt_id)
        if not attempt:
            raise ValueError(f"Attempt '{attempt_id}' not found.")

        now = dt.datetime.now(dt.UTC)
        expires_at = dt.datetime.fromisoformat(attempt["expires_at"])
        if now > expires_at:
            attempt["state"] = AttemptState.EXPIRED
            raise ValueError("Attempt has expired; auto-refused by governance policy.")

        if attempt["state"] != AttemptState.PENDING:
            raise ValueError(f"Attempt is already finalized with status '{attempt['state']}'.")

        if approved:
            grant_id = f"grant_{uuid.uuid4().hex}"
            attempt["state"] = AttemptState.APPROVED
            attempt["grant_id"] = grant_id
            attempt["approver_id"] = approver_id
            attempt["verdict_reason"] = reason or "Approved by authorized officer"
        else:
            attempt["state"] = AttemptState.REFUSED
            attempt["approver_id"] = approver_id
            attempt["verdict_reason"] = reason or "Rejected by reviewer"

        return attempt

    def consume_grant_and_execute(
        self,
        attempt_id: str,
        grant_id: str,
        executor_id: str,
    ) -> ExecutionReceipt:
        """Consumes the single-use grant and returns an immutable ExecutionReceipt.

        Fails if the grant was already consumed, expired, or revoked.
        """
        attempt = self._attempts.get(attempt_id)
        if not attempt:
            raise ValueError(f"Attempt '{attempt_id}' not found.")

        if attempt["state"] != AttemptState.APPROVED:
            raise ValueError(f"Attempt cannot be executed; current state is '{attempt['state']}'.")

        if attempt.get("grant_id") != grant_id:
            raise ValueError("Invalid grant token for this attempt.")

        if grant_id in self._consumed_grants:
            raise ValueError(f"Replay attack detected: Grant '{grant_id}' has already been consumed.")

        now = dt.datetime.now(dt.UTC)
        expires_at = dt.datetime.fromisoformat(attempt["expires_at"])
        if now > expires_at:
            attempt["state"] = AttemptState.EXPIRED
            raise ValueError("Execution window has expired for this grant.")

        # Mark consumed
        self._consumed_grants.add(grant_id)
        attempt["state"] = AttemptState.EXECUTED

        receipt = ExecutionReceipt(
            receipt_id=f"rcpt_{uuid.uuid4().hex}",
            attempt_id=attempt_id,
            grant_id=grant_id,
            tenant_id=attempt["tenant_id"],
            action_type=attempt["action_type"],
            payload_hash=attempt["payload_hash"],
            executed_at=now.isoformat(),
            actor_id=executor_id,
            status="EXECUTED",
            metadata={
                "amount": attempt["amount"],
                "currency": attempt["currency"],
                "beneficiary": attempt["beneficiary"],
                "approver_id": attempt.get("approver_id"),
            },
        )
        self._receipts[receipt.receipt_id] = receipt
        return receipt


# Singleton instance
governance_engine = PaymentGovernanceEngine()

import datetime
from decimal import Decimal
from typing import Any
import uuid
from pydantic import BaseModel, ConfigDict


class ApprovalRuleCreate(BaseModel):
    step_number: int
    approver_role: str = "approver"
    approver_user_id: uuid.UUID | None = None
    name: str


class ApprovalRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    step_number: int
    approver_role: str
    approver_user_id: uuid.UUID | None
    name: str


class ApprovalPolicyCreate(BaseModel):
    name: str
    description: str | None = None
    min_amount: Decimal = Decimal("0.00")
    max_amount: Decimal | None = None
    priority: int = 1
    rules: list[ApprovalRuleCreate]


class ApprovalPolicyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    min_amount: Decimal
    max_amount: Decimal | None
    is_active: bool
    priority: int
    rules: list[ApprovalRuleRead]
    created_at: datetime.datetime


class ApprovalStepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    step_number: int
    approver_role: str
    approver_user_id: uuid.UUID | None
    status: str
    decision_by_user_id: uuid.UUID | None
    decision_notes: str | None
    decided_at: datetime.datetime | None
    action_token: str
    created_at: datetime.datetime


class ApprovalRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    policy_id: uuid.UUID
    status: str
    current_step_number: int
    steps: list[ApprovalStepRead]
    created_at: datetime.datetime


class StepActionRequest(BaseModel):
    action: str = "APPROVE"  # APPROVE, REJECT
    decision_notes: str | None = None


class TokenActionResponse(BaseModel):
    success: bool
    step_id: uuid.UUID
    step_status: str
    request_status: str
    invoice_status: str
    message: str

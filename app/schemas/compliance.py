import datetime
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict


class ComplianceResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    check_code: str
    status: str
    severity: str
    message: str
    evidence: dict[str, Any]
    created_at: datetime.datetime


class ComplianceCheckResponse(BaseModel):
    invoice_id: uuid.UUID
    invoice_status: str
    passed: bool
    results: list[ComplianceResultRead]


class ValidationRuleConfigCreate(BaseModel):
    rule_code: str
    rule_name: str
    is_enabled: bool = True
    severity: str = "BLOCK"
    parameters: dict[str, Any] = {}


class ValidationRuleConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_code: str
    rule_name: str
    is_enabled: bool
    severity: str
    parameters: dict[str, Any]
    created_at: datetime.datetime

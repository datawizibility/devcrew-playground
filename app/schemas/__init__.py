import uuid

import email_validator
from pydantic import BaseModel, EmailStr, Field

from app.schemas.extraction import (
    ExtractedHeader,
    ExtractedLineItem,
    ExtractionResult,
    FieldConfidence,
)
from app.schemas.invoice import (
    DocumentOut,
    InvoiceIntakeResponse,
    InvoiceLineOut,
    InvoiceOut,
)

email_validator.SPECIAL_USE_DOMAIN_NAMES = ()


class BootstrapRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    admin_email: EmailStr
    admin_password: str = Field(min_length=8)


class BootstrapResponse(BaseModel):
    tenant_id: uuid.UUID
    admin_user_id: uuid.UUID
    access_token: str


class LoginRequest(BaseModel):
    tenant_id: uuid.UUID
    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    access_token: str
    role: str


__all__ = [
    "BootstrapRequest",
    "BootstrapResponse",
    "DocumentOut",
    "ExtractedHeader",
    "ExtractedLineItem",
    "ExtractionResult",
    "FieldConfidence",
    "InvoiceIntakeResponse",
    "InvoiceLineOut",
    "InvoiceOut",
    "LoginRequest",
    "LoginResponse",
]

import datetime as dt
import uuid
from typing import Any

import jwt

from app.config import settings


def generate_action_token(
    tenant_id: uuid.UUID,
    step_id: uuid.UUID,
    action: str = "APPROVE",
    expires_in_seconds: int = 7 * 24 * 3600,  # 7 days default
) -> str:
    """Generates a cryptographically signed one-click approval action token."""
    now = dt.datetime.now(dt.UTC)
    payload: dict[str, Any] = {
        "tenant_id": str(tenant_id),
        "step_id": str(step_id),
        "action": action,
        "iat": now,
        "exp": now + dt.timedelta(seconds=expires_in_seconds),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def verify_action_token(token: str) -> dict[str, Any]:
    """Verifies and decodes a signed action token. Raises ValueError if invalid or expired."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return payload
    except jwt.ExpiredSignatureError:
        raise ValueError("Action token has expired")
    except jwt.PyJWTError:
        raise ValueError("Invalid or tampered action token")

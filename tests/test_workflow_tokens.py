import uuid

import pytest

from app.services.workflow.tokens import generate_action_token, verify_action_token


def test_generate_and_verify_action_token():
    tenant_id = uuid.uuid4()
    step_id = uuid.uuid4()

    token = generate_action_token(tenant_id=tenant_id, step_id=step_id, action="APPROVE")
    assert isinstance(token, str)
    assert len(token) > 20

    payload = verify_action_token(token)
    assert payload["tenant_id"] == str(tenant_id)
    assert payload["step_id"] == str(step_id)
    assert payload["action"] == "APPROVE"


def test_tampered_token_fails_verification():
    tenant_id = uuid.uuid4()
    step_id = uuid.uuid4()

    token = generate_action_token(tenant_id=tenant_id, step_id=step_id, action="APPROVE")
    tampered = token[:-4] + "fake"

    with pytest.raises(ValueError, match="Invalid or tampered action token"):
        verify_action_token(tampered)


def test_expired_token_fails_verification():
    tenant_id = uuid.uuid4()
    step_id = uuid.uuid4()

    # Expire immediately
    token = generate_action_token(tenant_id=tenant_id, step_id=step_id, action="APPROVE", expires_in_seconds=-10)

    with pytest.raises(ValueError, match="Action token has expired"):
        verify_action_token(token)

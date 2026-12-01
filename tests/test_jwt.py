from datetime import UTC, datetime, timedelta

import jwt
import pytest

from src.config import settings
from src.security.jwt import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
)


def test_access_token_roundtrip():
    assert decode_token(create_access_token(42), "access") == 42


def test_token_type_mismatch_is_rejected():
    with pytest.raises(InvalidTokenError):
        decode_token(create_refresh_token(1), "access")


def test_expired_token_is_rejected():
    token = jwt.encode(
        {"sub": "1", "type": "access", "exp": datetime.now(UTC) - timedelta(seconds=1)},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(InvalidTokenError):
        decode_token(token, "access")


def test_tampered_token_is_rejected():
    with pytest.raises(InvalidTokenError):
        decode_token(create_access_token(1) + "x", "access")


def test_refresh_tokens_are_unique():
    assert create_refresh_token(1) != create_refresh_token(1)

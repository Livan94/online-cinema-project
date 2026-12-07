from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.models import ActivationToken, User

BASE_URL = "/api/v1/accounts"
CREDENTIALS = {"email": "user@example.com", "password": "Str0ng!Pass"}


async def get_user(session_maker, email: str) -> User | None:
    async with session_maker() as session:
        return await session.scalar(
            select(User).where(User.email == email).options(selectinload(User.activation_token))
        )


async def register(client) -> None:
    response = await client.post(f"{BASE_URL}/register", json=CREDENTIALS)
    assert response.status_code == 201


async def test_register_creates_inactive_user_and_sends_email(client, session_maker, sent_emails):
    response = await client.post(f"{BASE_URL}/register", json=CREDENTIALS)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "user@example.com"
    assert body["is_active"] is False
    assert "password" not in body and "hashed_password" not in body

    user = await get_user(session_maker, "user@example.com")
    assert user is not None and user.activation_token is not None
    assert len(sent_emails) == 1
    assert sent_emails[0][0] == "user@example.com"
    assert user.activation_token.token in sent_emails[0][2]


async def test_register_duplicate_email_returns_409(client):
    await register(client)
    response = await client.post(
        f"{BASE_URL}/register", json={**CREDENTIALS, "email": "USER@example.com"}
    )
    assert response.status_code == 409


async def test_register_weak_password_returns_422(client):
    response = await client.post(f"{BASE_URL}/register", json={**CREDENTIALS, "password": "weak"})
    assert response.status_code == 422


async def test_register_invalid_email_returns_422(client):
    response = await client.post(
        f"{BASE_URL}/register", json={**CREDENTIALS, "email": "not-an-email"}
    )
    assert response.status_code == 422


async def test_activate_account_success(client, session_maker):
    await register(client)
    user = await get_user(session_maker, "user@example.com")

    response = await client.post(
        f"{BASE_URL}/activate", json={"token": user.activation_token.token}
    )

    assert response.status_code == 200
    user = await get_user(session_maker, "user@example.com")
    assert user.is_active is True
    assert user.activation_token is None


async def test_activate_with_invalid_token_returns_400(client):
    response = await client.post(f"{BASE_URL}/activate", json={"token": "nonexistent"})
    assert response.status_code == 400


async def test_activate_with_expired_token_returns_400(client, session_maker):
    await register(client)
    async with session_maker() as session:
        activation = await session.scalar(select(ActivationToken))
        token = activation.token
        activation.expires_at = datetime.now(UTC) - timedelta(hours=1)
        await session.commit()

    response = await client.post(f"{BASE_URL}/activate", json={"token": token})

    assert response.status_code == 400
    assert (await get_user(session_maker, "user@example.com")).is_active is False


async def test_resend_activation_issues_new_token(client, session_maker, sent_emails):
    await register(client)
    old_token = (await get_user(session_maker, "user@example.com")).activation_token.token

    response = await client.post(
        f"{BASE_URL}/activation/resend", json={"email": "user@example.com"}
    )

    assert response.status_code == 200
    new_token = (await get_user(session_maker, "user@example.com")).activation_token.token
    assert new_token != old_token
    assert len(sent_emails) == 2
    assert new_token in sent_emails[1][2]


async def test_resend_for_unknown_email_sends_nothing(client, sent_emails):
    response = await client.post(
        f"{BASE_URL}/activation/resend", json={"email": "ghost@example.com"}
    )
    assert response.status_code == 200
    assert sent_emails == []


async def test_resend_for_active_user_sends_nothing(client, session_maker, sent_emails):
    await register(client)
    token = (await get_user(session_maker, "user@example.com")).activation_token.token
    await client.post(f"{BASE_URL}/activate", json={"token": token})
    sent_emails.clear()

    response = await client.post(
        f"{BASE_URL}/activation/resend", json={"email": "user@example.com"}
    )

    assert response.status_code == 200
    assert sent_emails == []

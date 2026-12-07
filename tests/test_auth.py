from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from src.models import PasswordResetToken, RefreshToken

BASE = "/api/v1/auth"
CREDENTIALS = {"email": "user@example.com", "password": "Str0ng!Pass"}


async def login(client, **overrides):
    return await client.post(f"{BASE}/login", json={**CREDENTIALS, **overrides})


async def get_reset_token(session_maker) -> str:
    async with session_maker() as session:
        return await session.scalar(select(PasswordResetToken.token))


async def test_login_returns_token_pair_and_stores_refresh_token(
    client, create_user, session_maker
):
    await create_user()
    response = await login(client)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    async with session_maker() as session:
        assert await session.scalar(select(RefreshToken.token)) == body["refresh_token"]


@pytest.mark.parametrize(
    "overrides",
    [{"password": "Wrong!Pass1"}, {"email": "ghost@example.com"}],
)
async def test_login_with_bad_credentials_returns_401(client, create_user, overrides):
    await create_user()
    assert (await login(client, **overrides)).status_code == 401


async def test_login_inactive_user_returns_403(client, create_user):
    await create_user(is_active=False)
    assert (await login(client)).status_code == 403


async def test_refresh_returns_working_access_token(client, create_user):
    await create_user()
    tokens = (await login(client)).json()

    response = await client.post(f"{BASE}/refresh", json={"refresh_token": tokens["refresh_token"]})

    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    me = await client.get(f"{BASE}/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "user@example.com"


async def test_refresh_with_access_token_returns_401(client, create_user):
    await create_user()
    tokens = (await login(client)).json()
    response = await client.post(f"{BASE}/refresh", json={"refresh_token": tokens["access_token"]})
    assert response.status_code == 401


async def test_refresh_with_garbage_returns_401(client):
    response = await client.post(f"{BASE}/refresh", json={"refresh_token": "garbage"})
    assert response.status_code == 401


async def test_logout_revokes_refresh_token(client, create_user):
    await create_user()
    tokens = (await login(client)).json()

    logout = await client.post(f"{BASE}/logout", json={"refresh_token": tokens["refresh_token"]})
    refresh = await client.post(f"{BASE}/refresh", json={"refresh_token": tokens["refresh_token"]})

    assert logout.status_code == 200
    assert refresh.status_code == 401


async def test_me_requires_authentication(client):
    assert (await client.get(f"{BASE}/me")).status_code in (401, 403)


async def test_me_returns_user_with_group(client, create_user, auth_headers):
    await create_user()
    response = await client.get(f"{BASE}/me", headers=await auth_headers())
    assert response.status_code == 200
    assert response.json()["group"] == "USER"


async def test_change_password_success(client, create_user, auth_headers):
    await create_user()
    headers = await auth_headers()

    response = await client.post(
        f"{BASE}/password/change",
        json={"old_password": "Str0ng!Pass", "new_password": "N3w!Passw0rd"},
        headers=headers,
    )

    assert response.status_code == 200
    assert (await login(client)).status_code == 401
    assert (await login(client, password="N3w!Passw0rd")).status_code == 200


async def test_change_password_with_wrong_old_password_returns_400(
    client, create_user, auth_headers
):
    await create_user()
    response = await client.post(
        f"{BASE}/password/change",
        json={"old_password": "Wrong!Pass1", "new_password": "N3w!Passw0rd"},
        headers=await auth_headers(),
    )
    assert response.status_code == 400


async def test_change_password_with_weak_new_password_returns_422(
    client, create_user, auth_headers
):
    await create_user()
    response = await client.post(
        f"{BASE}/password/change",
        json={"old_password": "Str0ng!Pass", "new_password": "weak"},
        headers=await auth_headers(),
    )
    assert response.status_code == 422


async def test_change_password_revokes_refresh_tokens(client, create_user):
    await create_user()
    tokens = (await login(client)).json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    await client.post(
        f"{BASE}/password/change",
        json={"old_password": "Str0ng!Pass", "new_password": "N3w!Passw0rd"},
        headers=headers,
    )
    response = await client.post(f"{BASE}/refresh", json={"refresh_token": tokens["refresh_token"]})

    assert response.status_code == 401


async def test_forgot_password_sends_email_to_active_user(
    client, create_user, sent_emails, session_maker
):
    await create_user()
    response = await client.post(f"{BASE}/password/forgot", json={"email": "user@example.com"})

    assert response.status_code == 200
    assert len(sent_emails) == 1
    assert await get_reset_token(session_maker) in sent_emails[0][2]


@pytest.mark.parametrize(
    "email, active", [("ghost@example.com", True), ("user@example.com", False)]
)
async def test_forgot_password_sends_nothing_for_unknown_or_inactive(
    client, create_user, sent_emails, email, active
):
    await create_user(is_active=active)
    response = await client.post(f"{BASE}/password/forgot", json={"email": email})
    assert response.status_code == 200
    assert sent_emails == []


async def test_reset_password_success(client, create_user, session_maker):
    await create_user()
    await client.post(f"{BASE}/password/forgot", json={"email": "user@example.com"})
    token = await get_reset_token(session_maker)

    response = await client.post(
        f"{BASE}/password/reset", json={"token": token, "new_password": "N3w!Passw0rd"}
    )

    assert response.status_code == 200
    assert (await login(client, password="N3w!Passw0rd")).status_code == 200
    assert await get_reset_token(session_maker) is None


async def test_reset_password_with_invalid_token_returns_400(client):
    response = await client.post(
        f"{BASE}/password/reset", json={"token": "nope", "new_password": "N3w!Passw0rd"}
    )
    assert response.status_code == 400


async def test_reset_password_with_expired_token_returns_400(client, create_user, session_maker):
    await create_user()
    await client.post(f"{BASE}/password/forgot", json={"email": "user@example.com"})
    async with session_maker() as session:
        reset = await session.scalar(select(PasswordResetToken))
        token = reset.token
        reset.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    response = await client.post(
        f"{BASE}/password/reset", json={"token": token, "new_password": "N3w!Passw0rd"}
    )

    assert response.status_code == 400

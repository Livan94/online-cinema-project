import pytest
from sqlalchemy import select

from src.models import User, UserGroupEnum

BASE = "/api/v1/admin/users"


async def test_admin_can_change_user_group(client, create_user, auth_headers, session_maker):
    await create_user("admin@example.com", group=UserGroupEnum.ADMIN)
    target = await create_user("target@example.com")

    response = await client.patch(
        f"{BASE}/{target.id}/group",
        json={"group": "MODERATOR"},
        headers=await auth_headers("admin@example.com"),
    )

    assert response.status_code == 200
    assert response.json()["group"] == "MODERATOR"
    me = await client.get("/api/v1/auth/me", headers=await auth_headers("target@example.com"))
    assert me.json()["group"] == "MODERATOR"


async def test_change_group_with_invalid_value_returns_422(client, create_user, auth_headers):
    await create_user("admin@example.com", group=UserGroupEnum.ADMIN)
    target = await create_user("target@example.com")
    response = await client.patch(
        f"{BASE}/{target.id}/group",
        json={"group": "ROOT"},
        headers=await auth_headers("admin@example.com"),
    )
    assert response.status_code == 422


async def test_admin_can_activate_user_manually(client, create_user, auth_headers, session_maker):
    await create_user("admin@example.com", group=UserGroupEnum.ADMIN)
    target = await create_user("target@example.com", is_active=False)

    response = await client.post(
        f"{BASE}/{target.id}/activate", headers=await auth_headers("admin@example.com")
    )

    assert response.status_code == 200
    async with session_maker() as session:
        assert await session.scalar(select(User.is_active).where(User.id == target.id)) is True


async def test_unknown_user_returns_404(client, create_user, auth_headers):
    await create_user("admin@example.com", group=UserGroupEnum.ADMIN)
    response = await client.post(
        f"{BASE}/9999/activate", headers=await auth_headers("admin@example.com")
    )
    assert response.status_code == 404


@pytest.mark.parametrize("group", [UserGroupEnum.USER, UserGroupEnum.MODERATOR])
async def test_non_admins_are_forbidden(client, create_user, auth_headers, group):
    await create_user("staff@example.com", group=group)
    target = await create_user("target@example.com", is_active=False)

    response = await client.post(
        f"{BASE}/{target.id}/activate", headers=await auth_headers("staff@example.com")
    )

    assert response.status_code == 403


async def test_admin_endpoints_require_authentication(client):
    response = await client.post(f"{BASE}/1/activate")
    assert response.status_code in (401, 403)

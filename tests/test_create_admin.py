import pytest
from sqlalchemy import select

from src.models import UserGroupEnum
from src.models.accounts import User
from src.scripts.create_admin import create_admin


async def test_create_admin_creates_active_admin(session_maker):
    async with session_maker() as session:
        await create_admin(session, "Root@Example.com", "Str0ng!Pass")
    async with session_maker() as session:
        user = await session.scalar(select(User))
        await session.refresh(user, ["group"])
    assert user.email == "root@example.com"
    assert user.is_active is True
    assert user.group.name == UserGroupEnum.ADMIN


async def test_create_admin_promotes_existing_user(session_maker, create_user):
    await create_user("user@example.com", is_active=False)
    async with session_maker() as session:
        user = await create_admin(session, "user@example.com", "Str0ng!Pass")
    assert user.is_active is True


async def test_create_admin_rejects_weak_password(session_maker):
    async with session_maker() as session:
        with pytest.raises(ValueError):
            await create_admin(session, "root@example.com", "weak")

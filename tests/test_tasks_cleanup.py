from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from src.models import ActivationToken, PasswordResetToken, RefreshToken
from src.tasks.cleanup import delete_expired_tokens


async def test_delete_expired_tokens_removes_only_expired(session_maker, create_user):
    old_user = await create_user("old@example.com", is_active=False)
    new_user = await create_user("new@example.com", is_active=False)
    past = datetime.now(UTC) - timedelta(hours=1)
    future = datetime.now(UTC) + timedelta(hours=1)
    async with session_maker() as session:
        session.add_all(
            [
                ActivationToken(user_id=old_user.id, token="a-old", expires_at=past),
                ActivationToken(user_id=new_user.id, token="a-new", expires_at=future),
                PasswordResetToken(user_id=old_user.id, token="p-old", expires_at=past),
                RefreshToken(user_id=old_user.id, token="r-old", expires_at=past),
                RefreshToken(user_id=new_user.id, token="r-new", expires_at=future),
            ]
        )
        await session.commit()

    async with session_maker() as session:
        deleted = await delete_expired_tokens(session)

    assert deleted == {"activation_tokens": 1, "password_reset_tokens": 1, "refresh_tokens": 1}
    async with session_maker() as session:
        assert await session.scalar(select(ActivationToken.token)) == "a-new"
        assert await session.scalar(select(RefreshToken.token)) == "r-new"
        assert await session.scalar(select(func.count()).select_from(PasswordResetToken)) == 0


async def test_delete_expired_tokens_without_expired_returns_zeros(session_maker):
    async with session_maker() as session:
        deleted = await delete_expired_tokens(session)
    assert deleted == {"activation_tokens": 0, "password_reset_tokens": 0, "refresh_tokens": 0}

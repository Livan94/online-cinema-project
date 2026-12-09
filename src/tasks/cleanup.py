import asyncio
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.celery_app import celery_app
from src.config import settings
from src.models import ActivationToken, PasswordResetToken, RefreshToken
from src.services.db_utils import rows_affected

EXPIRING_MODELS = (ActivationToken, PasswordResetToken, RefreshToken)


async def delete_expired_tokens(session: AsyncSession) -> dict[str, int]:
    now = datetime.now(UTC)
    deleted: dict[str, int] = {}
    for model in EXPIRING_MODELS:
        result = await session.execute(delete(model).where(model.expires_at < now))
        deleted[model.__tablename__] = rows_affected(result)
    await session.commit()
    return deleted


async def _run_cleanup() -> dict[str, int]:
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine)() as session:
            return await delete_expired_tokens(session)
    finally:
        await engine.dispose()


@celery_app.task(name="tokens.cleanup_expired")
def cleanup_expired_tokens() -> dict[str, int]:
    return asyncio.run(_run_cleanup())

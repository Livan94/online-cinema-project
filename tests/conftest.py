import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.config import settings
from src.database import Base, get_db
from src.dependencies import get_email_sender
from src.main import app
from src.models import UserGroup, UserGroupEnum

TEST_DB_NAME = f"{settings.POSTGRES_DB}_test"


def _db_url(database: str):
    return settings.database_url.set(database=database)


@pytest.fixture(scope="session")
async def engine():
    admin = create_async_engine(_db_url("postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    async with admin.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)'))
        await conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    await admin.dispose()

    test_engine = create_async_engine(_db_url(TEST_DB_NAME), poolclass=NullPool)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield test_engine
    await test_engine.dispose()


@pytest.fixture
async def session_maker(engine):
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        session.add_all([UserGroup(name=group) for group in UserGroupEnum])
        await session.commit()
    yield maker
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE user_groups RESTART IDENTITY CASCADE"))


@pytest.fixture
def sent_emails() -> list[tuple[str, str, str]]:
    return []


@pytest.fixture
async def client(session_maker, sent_emails):
    async def override_get_db():
        async with session_maker() as session:
            yield session

    async def fake_send_email(to: str, subject: str, body: str) -> None:
        sent_emails.append((to, subject, body))

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_email_sender] = lambda: fake_send_email
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client
    app.dependency_overrides.clear()

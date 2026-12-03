import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.config import settings
from src.database import Base, get_db
from src.dependencies import get_email_sender
from src.main import app
from src.models import (
    UserGroup,
    UserGroupEnum,
    User,
)
from src.security.passwords import hash_password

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
        tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE"))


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


@pytest.fixture
def create_user(session_maker):
    async def _create(
        email: str = "user@example.com",
        password: str = "Str0ng!Pass",
        group: UserGroupEnum = UserGroupEnum.USER,
        is_active: bool = True,
    ) -> User:
        async with session_maker() as session:
            group_obj = await session.scalar(select(UserGroup).where(UserGroup.name == group))
            user = User(
                email=email,
                hashed_password=hash_password(password),
                is_active=is_active,
                group_id=group_obj.id,
            )
            session.add(user)
            await session.commit()
            return user

    return _create


@pytest.fixture
def auth_headers(client):
    async def _login(email: str = "user@example.com", password: str = "Str0ng!Pass") -> dict[str, str]:
        response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login


@pytest.fixture
async def moderator_headers(create_user, auth_headers) -> dict[str, str]:
    await create_user("moderator@example.com", group=UserGroupEnum.MODERATOR)
    return await auth_headers("moderator@example.com")


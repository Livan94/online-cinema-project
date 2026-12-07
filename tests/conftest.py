import pytest
import json
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from decimal import Decimal
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from src.config import settings
from src.database import Base, get_db
from src.dependencies import get_email_sender, get_payment_gateway
from src.main import app
from src.models import (
    UserGroup,
    UserGroupEnum,
    User,
    Certification,
    Director,
    Genre,
    Movie,
    Star,
)
from src.security.passwords import hash_password
from src.security import passwords
from src.services.payment_gateway import CheckoutSession, PaymentGatewayError, RefundResult
from src.services.payment_gateway import parse_event

TEST_DB_NAME = f"{settings.POSTGRES_DB}_test"


def _db_url(database: str):
    return settings.database_url.set(database=database)


@pytest.fixture(scope="session")
async def engine():
    admin = create_async_engine(
        _db_url("postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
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
async def client(session_maker, sent_emails, payment_gateway):
    async def override_get_db():
        async with session_maker() as session:
            yield session

    async def fake_send_email(to: str, subject: str, body: str) -> None:
        sent_emails.append((to, subject, body))

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_email_sender] = lambda: fake_send_email
    app.dependency_overrides[get_payment_gateway] = lambda: payment_gateway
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
    async def _login(
        email: str = "user@example.com", password: str = "Str0ng!Pass"
    ) -> dict[str, str]:
        response = await client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        )
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login


@pytest.fixture
async def moderator_headers(create_user, auth_headers) -> dict[str, str]:
    await create_user("moderator@example.com", group=UserGroupEnum.MODERATOR)
    return await auth_headers("moderator@example.com")


@pytest.fixture
async def catalog(session_maker) -> dict[str, int]:
    pg13, rated_r = Certification(name="PG-13"), Certification(name="R")
    scifi, drama = Genre(name="Sci-Fi"), Genre(name="Drama")
    nolan, tarantino = Director(name="Christopher Nolan"), Director(name="Quentin Tarantino")
    dicaprio, pitt = Star(name="Leonardo DiCaprio"), Star(name="Brad Pitt")

    movies = [
        Movie(
            name="Inception",
            year=2010,
            time=148,
            imdb=8.8,
            votes=2_500_000,
            description="A thief who steals secrets through dreams.",
            price=Decimal("9.99"),
            certification=pg13,
            genres=[scifi],
            directors=[nolan],
            stars=[dicaprio],
        ),
        Movie(
            name="Interstellar",
            year=2014,
            time=169,
            imdb=8.7,
            votes=2_000_000,
            description="Explorers travel through a wormhole in space.",
            price=Decimal("12.50"),
            certification=pg13,
            genres=[scifi, drama],
            directors=[nolan],
            stars=[],
        ),
        Movie(
            name="Pulp Fiction",
            year=1994,
            time=154,
            imdb=8.9,
            votes=2_100_000,
            description="Intertwined crime stories in Los Angeles.",
            price=Decimal("7.00"),
            certification=rated_r,
            genres=[drama],
            directors=[tarantino],
            stars=[pitt],
        ),
        Movie(
            name="Once Upon a Time in Hollywood",
            year=2019,
            time=161,
            imdb=7.6,
            votes=800_000,
            description="An actor and his stunt double in 1969.",
            price=Decimal("11.00"),
            certification=rated_r,
            genres=[drama],
            directors=[tarantino],
            stars=[dicaprio, pitt],
        ),
    ]
    async with session_maker() as session:
        session.add_all(movies)
        await session.commit()

    return {
        "scifi": scifi.id,
        "drama": drama.id,
        "nolan": nolan.id,
        "tarantino": tarantino.id,
        "dicaprio": dicaprio.id,
        "pitt": pitt.id,
        "pg13": pg13.id,
        "r": rated_r.id,
    }


@pytest.fixture
async def user_headers(create_user, auth_headers) -> dict[str, str]:
    await create_user("user@example.com")
    return await auth_headers("user@example.com")


@pytest.fixture
async def other_headers(create_user, auth_headers) -> dict[str, str]:
    await create_user("other@example.com")
    return await auth_headers("other@example.com")


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    monkeypatch.setattr(
        passwords,
        "_password_hash",
        PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8, parallelism=1),)),
    )


@pytest.fixture
async def movie_ids(client, catalog) -> dict[str, int]:
    response = await client.get("/api/v1/movies", params={"page_size": 100})
    return {movie["name"]: movie["id"] for movie in response.json()["items"]}


@pytest.fixture
def write_comment(client):
    async def _write(headers, movie_id, text="Nice!", parent_id=None) -> dict:
        payload = {"text": text}
        if parent_id is not None:
            payload["parent_id"] = parent_id
        response = await client.post(
            f"/api/v1/movies/{movie_id}/comments", json=payload, headers=headers
        )
        assert response.status_code == 201, response.text
        return response.json()

    return _write


class FakePaymentGateway:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.error: Exception | None = None
        self.refunds: list[dict] = []
        self.refund_error: Exception | None = None

    async def create_checkout_session(self, **kwargs) -> CheckoutSession:
        if self.error:
            raise self.error
        self.calls.append(kwargs)
        return CheckoutSession(id="cs_test_123", url="https://checkout.stripe.test/cs_test_123")

    async def refund_payment(self, *, payment_intent_id: str, idempotency_key: str):
        if self.refund_error:
            raise self.refund_error
        self.refunds.append(
            {"payment_intent_id": payment_intent_id, "idempotency_key": idempotency_key}
        )
        return RefundResult(id="re_test_1", status="succeeded")

    def parse_webhook(self, payload: bytes, signature: str):
        if signature != "valid":
            raise PaymentGatewayError("Invalid webhook signature")
        return parse_event(json.loads(payload))


@pytest.fixture
def payment_gateway() -> FakePaymentGateway:
    return FakePaymentGateway()

import asyncio
import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config import settings
from src.models import (
    Cart,
    CartItem,
    Certification,
    Director,
    Genre,
    Movie,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentItem,
    PaymentStatus,
    Star,
    User,
    UserGroup,
    UserGroupEnum,
)
from src.security.passwords import hash_password

DEFAULT_PATH = Path("data/seed_test.json")
MOVIE_COLUMNS = set(Movie.__table__.columns.keys())


async def seed_groups(session: AsyncSession) -> dict[UserGroupEnum, UserGroup]:
    groups = {}
    for name in UserGroupEnum:
        group = await session.scalar(select(UserGroup).where(UserGroup.name == name))
        if group is None:
            group = UserGroup(name=name)
            session.add(group)
            await session.flush()
        groups[name] = group
    return groups


async def seed_users(
    session: AsyncSession, specs: list[dict], groups: dict[UserGroupEnum, UserGroup]
) -> dict[str, User]:
    users = {}
    for spec in specs:
        user = await session.scalar(select(User).where(User.email == spec["email"]))
        if user is None:
            user = User(
                email=spec["email"],
                hashed_password=hash_password(spec["password"]),
                is_active=True,
                group_id=groups[UserGroupEnum[spec["group"]]].id,
            )
            session.add(user)
            await session.flush()
        users[spec["email"]] = user
    return users


async def seed_movies(session: AsyncSession, specs: list[dict]) -> dict[str, Movie]:
    caches: dict[type, dict[str, object]] = {
        model: {} for model in (Certification, Genre, Director, Star)
    }

    async def named(model, name: str):
        cache = caches[model]
        if name not in cache:
            item = await session.scalar(select(model).where(model.name == name))
            if item is None:
                item = model(name=name)
                session.add(item)
                await session.flush()
            cache[name] = item
        return cache[name]

    movies = {}
    for spec in specs:
        movie = await session.scalar(
            select(Movie).where(
                Movie.name == spec["name"], Movie.year == spec["year"], Movie.time == spec["time"]
            )
        )
        if movie is None:
            fields = {key: value for key, value in spec.items() if key in MOVIE_COLUMNS}
            fields["price"] = Decimal(str(spec["price"]))
            movie = Movie(
                **fields,
                certification=await named(Certification, spec["certification"]),
                genres=[await named(Genre, name) for name in spec["genres"]],
                directors=[await named(Director, name) for name in spec["directors"]],
                stars=[await named(Star, name) for name in spec["stars"]],
            )
            session.add(movie)
            await session.flush()
        movies[spec["name"]] = movie
    return movies


async def seed_carts(
    session: AsyncSession, specs: list[dict], users: dict[str, User], movies: dict[str, Movie]
) -> None:
    for spec in specs:
        user = users[spec["user"]]
        if await session.scalar(select(Cart.id).where(Cart.user_id == user.id)) is not None:
            continue
        cart = Cart(user_id=user.id)
        session.add(cart)
        await session.flush()
        session.add_all(
            [CartItem(cart_id=cart.id, movie_id=movies[name].id) for name in spec["movies"]]
        )


async def seed_orders(
    session: AsyncSession, specs: list[dict], users: dict[str, User], movies: dict[str, Movie]
) -> bool:
    if await session.scalar(select(Order.id).limit(1)) is not None:
        return False
    for spec in specs:
        user = users[spec["user"]]
        chosen = [movies[name] for name in spec["movies"]]
        created_at = datetime.fromisoformat(spec["created_at"])
        order = Order(
            user_id=user.id,
            status=OrderStatus[spec["status"]],
            total_amount=sum((movie.price for movie in chosen), Decimal("0.00")),
            created_at=created_at,
        )
        session.add(order)
        await session.flush()
        items = [
            OrderItem(order_id=order.id, movie_id=movie.id, price_at_order=movie.price)
            for movie in chosen
        ]
        session.add_all(items)
        await session.flush()
        if payment_spec := spec.get("payment"):
            payment = Payment(
                user_id=user.id,
                order_id=order.id,
                status=PaymentStatus[payment_spec["status"]],
                amount=order.total_amount,
                external_payment_id=payment_spec["external_payment_id"],
                created_at=created_at,
            )
            payment.items = [
                PaymentItem(order_item_id=item.id, price_at_payment=item.price_at_order)
                for item in items
            ]
            session.add(payment)
    return True


async def seed(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    engine = create_async_engine(settings.database_url)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        groups = await seed_groups(session)
        users = await seed_users(session, data["users"], groups)
        movies = await seed_movies(session, data["movies"])
        await seed_carts(session, data.get("carts", []), users, movies)
        orders_created = await seed_orders(session, data.get("orders", []), users, movies)
        await session.commit()
    await engine.dispose()
    print(
        f"Seeded {len(users)} users, {len(movies)} movies, "
        f"{len(data.get('carts', []))} carts, "
        f"{len(data.get('orders', [])) if orders_created else 0} orders from {path}"
    )


if __name__ == "__main__":
    asyncio.run(seed(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH))

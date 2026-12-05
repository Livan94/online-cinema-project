from decimal import Decimal

from sqlalchemy import select

from src.models import Movie, Order, OrderItem, OrderStatus


async def me_id(client, headers) -> int:
    return (await client.get("/api/v1/auth/me", headers=headers)).json()["id"]


async def add_to_cart(client, headers, *movie_ids):
    for movie_id in movie_ids:
        response = await client.post(
            "/api/v1/cart/items", json={"movie_id": movie_id}, headers=headers
        )
        assert response.status_code == 201, response.text


async def insert_order(
    session_maker, user_id, movie_ids, status=OrderStatus.PAID, created_at=None
) -> int:
    async with session_maker() as session:
        rows = await session.execute(select(Movie.id, Movie.price).where(Movie.id.in_(movie_ids)))
        prices = dict(rows.all())
        extra = {"created_at": created_at} if created_at else {}
        order = Order(
            user_id=user_id,
            status=status,
            total_amount=sum(prices.values(), Decimal("0.00")),
            **extra,
        )
        session.add(order)
        await session.flush()
        session.add_all(
            [
                OrderItem(order_id=order.id, movie_id=movie_id, price_at_order=prices[movie_id])
                for movie_id in movie_ids
            ]
        )
        await session.commit()
        return order.id

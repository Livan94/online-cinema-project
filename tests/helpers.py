from decimal import Decimal

from sqlalchemy import select

from src.models import (
    Movie,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentItem,
    PaymentStatus,
)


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


async def insert_payment(
    session_maker,
    user_id,
    order_id,
    status=PaymentStatus.SUCCESSFUL,
    created_at=None,
    external_id=None,
    with_items=True,
) -> int:
    async with session_maker() as session:
        order = await session.get(Order, order_id)
        order_items = list(
            await session.scalars(
                select(OrderItem).where(OrderItem.order_id == order_id).order_by(OrderItem.id)
            )
        )
        extra = {"created_at": created_at} if created_at else {}
        payment = Payment(
            user_id=user_id,
            order_id=order_id,
            status=status,
            amount=order.total_amount,
            external_payment_id=external_id or f"pi_{order_id}_{status.value}",
            **extra,
        )
        if with_items:
            payment.items = [
                PaymentItem(order_item_id=item.id, price_at_payment=item.price_at_order)
                for item in order_items
            ]
        session.add(payment)
        await session.commit()
        return payment.id

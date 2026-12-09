from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Movie, Order, OrderItem, OrderStatus, User
from src.services.orders import get_own_order, paid_movie_ids
from src.services.payment_gateway import CheckoutItem


@dataclass
class PreparedOrder:
    order: Order
    items: list[CheckoutItem]
    price_changed: bool


def to_minor_units(price: Decimal) -> int:
    return int((price * 100).quantize(Decimal("1")))


async def prepare_order_for_payment(db: AsyncSession, user: User, order_id: int) -> PreparedOrder:
    order = await get_own_order(db, user, order_id)
    if order.status is not OrderStatus.PENDING:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Order is {order.status.value}; only pending orders can be paid",
        )

    rows = (
        await db.execute(
            select(OrderItem, Movie.name, Movie.price)
            .join(Movie, Movie.id == OrderItem.movie_id)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.id)
        )
    ).all()
    if not rows:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Order has no available movies. Cancel it and place a new one",
        )

    purchased = set(
        await db.scalars(
            paid_movie_ids(user.id).where(
                OrderItem.movie_id.in_([item.movie_id for item, _, _ in rows])
            )
        )
    )
    if purchased:
        names = ", ".join(name for item, name, _ in rows if item.movie_id in purchased)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Already purchased: {names}. Cancel this order and place a new one",
        )

    price_changed = False
    for item, _, current_price in rows:
        if item.price_at_order != current_price:
            item.price_at_order = current_price
            price_changed = True

    total = sum((price for _, _, price in rows), Decimal("0.00"))
    if total <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Order total must be greater than zero")

    order.total_amount = total
    await db.commit()

    items = [
        CheckoutItem(name=name, unit_amount=to_minor_units(item.price_at_order))
        for item, name, _ in rows
    ]
    return PreparedOrder(order=order, items=items, price_changed=price_changed)

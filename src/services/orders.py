import math
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Cart, CartItem, Movie, Order, OrderItem, OrderStatus, User
from src.schemas.catalog import MovieListParams
from src.schemas.orders import (
    ExcludedMovie,
    OrderItemResponse,
    OrderListResponse,
    OrderResponse,
)
from src.services import catalog


def paid_movie_ids(user_id: int):
    return (
        select(OrderItem.movie_id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.user_id == user_id, Order.status == OrderStatus.PAID)
    )


async def has_purchased(db: AsyncSession, user_id: int, movie_id: int) -> bool:
    found = await db.scalar(paid_movie_ids(user_id).where(OrderItem.movie_id == movie_id).limit(1))
    return found is not None


async def build_order_responses(db: AsyncSession, orders: list[Order]) -> list[OrderResponse]:
    if not orders:
        return []
    rows = await db.execute(
        select(OrderItem.order_id, OrderItem.movie_id, Movie.name, OrderItem.price_at_order)
        .join(Movie, Movie.id == OrderItem.movie_id)
        .where(OrderItem.order_id.in_([order.id for order in orders]))
        .order_by(OrderItem.id)
    )
    items: dict[int, list[OrderItemResponse]] = defaultdict(list)
    for order_id, movie_id, name, price in rows:
        items[order_id].append(
            OrderItemResponse(movie_id=movie_id, name=name, price_at_order=price)
        )
    return [
        OrderResponse(
            id=order.id,
            user_id=order.user_id,
            status=order.status,
            created_at=order.created_at,
            total_amount=order.total_amount,
            items=items[order.id],
        )
        for order in orders
    ]


async def create_order_from_cart(db: AsyncSession, user: User) -> tuple[Order, list[ExcludedMovie]]:
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())

    cart_rows = (
        await db.execute(
            select(Movie.id, Movie.name, Movie.price)
            .select_from(CartItem)
            .join(Cart, Cart.id == CartItem.cart_id)
            .join(Movie, Movie.id == CartItem.movie_id)
            .where(Cart.user_id == user.id)
            .order_by(CartItem.added_at, CartItem.id)
        )
    ).all()
    if not cart_rows:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cart is empty")

    cart_movie_ids = [row.id for row in cart_rows]
    purchased = set(
        await db.scalars(paid_movie_ids(user.id).where(OrderItem.movie_id.in_(cart_movie_ids)))
    )
    available = [row for row in cart_rows if row.id not in purchased]
    excluded = [
        ExcludedMovie(movie_id=row.id, name=row.name, reason="Already purchased")
        for row in cart_rows
        if row.id in purchased
    ]
    if not available:
        names = ", ".join(item.name for item in excluded)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"No movies available for purchase (already purchased: {names})",
        )

    pending_ids = set(
        await db.scalars(
            select(OrderItem.movie_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.user_id == user.id,
                Order.status == OrderStatus.PENDING,
                OrderItem.movie_id.in_([row.id for row in available]),
            )
        )
    )
    if pending_ids:
        names = ", ".join(row.name for row in available if row.id in pending_ids)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Already in a pending order: {names}. Pay or cancel that order first",
        )

    order = Order(
        user_id=user.id,
        status=OrderStatus.PENDING,
        total_amount=sum((row.price for row in available), Decimal("0.00")),
    )
    db.add(order)
    await db.flush()
    db.add_all(
        [
            OrderItem(order_id=order.id, movie_id=row.id, price_at_order=row.price)
            for row in available
        ]
    )
    if purchased:
        cart_id = select(Cart.id).where(Cart.user_id == user.id).scalar_subquery()
        await db.execute(
            delete(CartItem).where(CartItem.cart_id == cart_id, CartItem.movie_id.in_(purchased))
        )
    await db.commit()
    return order, excluded


async def get_own_order(db: AsyncSession, user: User, order_id: int) -> Order:
    order = await db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return order


async def cancel_order(db: AsyncSession, user: User, order_id: int) -> Order:
    order = await get_own_order(db, user, order_id)
    if order.status is OrderStatus.PAID:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Paid orders can only be canceled via a refund request"
        )
    if order.status is OrderStatus.CANCELED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Order is already canceled")
    order.status = OrderStatus.CANCELED
    await db.commit()
    return order


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


async def list_orders(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    user_id: int | None = None,
    order_status: OrderStatus | None = None,
    created_from: date | None = None,
    created_to: date | None = None,
) -> OrderListResponse:
    conditions = []
    if user_id is not None:
        conditions.append(Order.user_id == user_id)
    if order_status is not None:
        conditions.append(Order.status == order_status)
    if created_from is not None:
        conditions.append(Order.created_at >= day_start(created_from))
    if created_to is not None:
        conditions.append(Order.created_at < day_start(created_to + timedelta(days=1)))

    total = await db.scalar(select(func.count()).select_from(Order).where(*conditions)) or 0
    orders = list(
        (
            await db.scalars(
                select(Order)
                .where(*conditions)
                .order_by(Order.created_at.desc(), Order.id.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
        ).all()
    )
    return OrderListResponse(
        items=await build_order_responses(db, orders),
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size),
    )


async def list_purchased_movies(
    db: AsyncSession, user: User, params: MovieListParams
) -> tuple[list[Movie], int]:
    return await catalog.list_movies(
        db, params, extra_conditions=[Movie.id.in_(paid_movie_ids(user.id))]
    )

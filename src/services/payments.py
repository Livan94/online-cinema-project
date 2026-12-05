import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import (
    Movie, Order, OrderItem, OrderStatus, Payment, PaymentItem, PaymentStatus, User,
)
from src.services.cart import remove_movies_from_cart
from src.services.payment_gateway import WebhookEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PaidOrder:
    user_email: str
    order_id: int
    total: Decimal
    movie_names: list[str]


async def _payment_exists(db: AsyncSession, external_id: str) -> bool:
    found = await db.scalar(select(Payment.id).where(Payment.external_payment_id == external_id))
    return found is not None


async def _locked_order(db: AsyncSession, order_id: int) -> Order | None:
    return await db.scalar(select(Order).where(Order.id == order_id).with_for_update())


def _amount(event: WebhookEvent, fallback: Decimal) -> Decimal:
    if event.amount_total is None:
        return fallback
    return (Decimal(event.amount_total) / 100).quantize(Decimal("0.01"))


async def handle_checkout_completed(db: AsyncSession, event: WebhookEvent) -> PaidOrder | None:
    if not event.paid or event.order_id is None or not event.payment_intent_id:
        return None
    if await _payment_exists(db, event.payment_intent_id):
        return None
    order = await _locked_order(db, event.order_id)
    if order is None:
        logger.warning("Webhook for unknown order %s", event.order_id)
        return None
    if order.status is OrderStatus.PAID:
        logger.warning(
            "Order %s is already paid; payment %s needs a refund",
            order.id, event.payment_intent_id,
        )
        return None

    rows = (
        await db.execute(
            select(OrderItem, Movie.name)
            .join(Movie, Movie.id == OrderItem.movie_id)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.id)
        )
    ).all()
    amount = _amount(event, order.total_amount)
    if amount != order.total_amount:
        logger.warning("Order %s total %s differs from paid %s", order.id, order.total_amount, amount)

    payment = Payment(
        user_id=order.user_id,
        order_id=order.id,
        status=PaymentStatus.SUCCESSFUL,
        amount=amount,
        external_payment_id=event.payment_intent_id,
    )
    payment.items = [
        PaymentItem(order_item_id=item.id, price_at_payment=item.price_at_order)
        for item, _ in rows
    ]
    db.add(payment)
    order.status = OrderStatus.PAID
    await remove_movies_from_cart(db, order.user_id, [item.movie_id for item, _ in rows])
    user = await db.get(User, order.user_id)
    paid = PaidOrder(user.email, order.id, amount, [name for _, name in rows])
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return None
    return paid


async def handle_checkout_expired(db: AsyncSession, event: WebhookEvent) -> None:
    if event.order_id is None or not event.session_id:
        return
    if await _payment_exists(db, event.session_id):
        return
    order = await _locked_order(db, event.order_id)
    if order is None or order.status is not OrderStatus.PENDING:
        return
    db.add(
        Payment(
            user_id=order.user_id,
            order_id=order.id,
            status=PaymentStatus.CANCELED,
            amount=_amount(event, order.total_amount),
            external_payment_id=event.session_id,
        )
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()


async def process_event(db: AsyncSession, event: WebhookEvent) -> PaidOrder | None:
    if event.type == "checkout.session.completed":
        return await handle_checkout_completed(db, event)
    if event.type == "checkout.session.expired":
        await handle_checkout_expired(db, event)
    return None

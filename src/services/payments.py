import logging
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import (
    Movie,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentItem,
    PaymentStatus,
    User,
)
from src.schemas.payments import PaymentItemResponse, PaymentListResponse, PaymentResponse
from src.services.cart import remove_movies_from_cart
from src.services.orders import day_start, get_own_order
from src.services.payment_gateway import PaymentGateway, PaymentGatewayError, WebhookEvent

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


async def _reject_amount_mismatch(
    db: AsyncSession,
    gateway: PaymentGateway,
    order: Order,
    event: WebhookEvent,
    amount: Decimal,
) -> None:
    payment_intent_id = event.payment_intent_id
    assert payment_intent_id is not None
    order_id, user_id, expected = order.id, order.user_id, order.total_amount
    logger.error(
        "Order %s expected %s but received %s (payment %s); refunding, order stays pending",
        order_id,
        expected,
        amount,
        payment_intent_id,
    )
    await db.rollback()
    await gateway.refund_payment(
        payment_intent_id=payment_intent_id,
        idempotency_key=f"amount-mismatch-{payment_intent_id}",
    )
    db.add(
        Payment(
            user_id=user_id,
            order_id=order_id,
            status=PaymentStatus.REFUNDED,
            amount=amount,
            external_payment_id=payment_intent_id,
        )
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()


async def handle_checkout_completed(
    db: AsyncSession, event: WebhookEvent, gateway: PaymentGateway
) -> PaidOrder | None:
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
            "Order %s is already paid; refunding duplicate payment %s",
            order.id,
            event.payment_intent_id,
        )
        await db.rollback()
        await gateway.refund_payment(
            payment_intent_id=event.payment_intent_id,
            idempotency_key=f"duplicate-{event.payment_intent_id}",
        )
        return None

    amount = _amount(event, order.total_amount)
    if amount != order.total_amount:
        await _reject_amount_mismatch(db, gateway, order, event, amount)
        return None

    rows = (
        await db.execute(
            select(OrderItem, Movie.name)
            .join(Movie, Movie.id == OrderItem.movie_id)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.id)
        )
    ).all()

    payment = Payment(
        user_id=order.user_id,
        order_id=order.id,
        status=PaymentStatus.SUCCESSFUL,
        amount=amount,
        external_payment_id=event.payment_intent_id,
    )
    payment.items = [
        PaymentItem(order_item_id=item.id, price_at_payment=item.price_at_order) for item, _ in rows
    ]
    db.add(payment)
    order.status = OrderStatus.PAID
    await remove_movies_from_cart(db, order.user_id, [item.movie_id for item, _ in rows])
    user = await db.get_one(User, order.user_id)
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


async def _mark_refunded(db: AsyncSession, payment_intent_id: str) -> None:
    payment = await db.scalar(
        select(Payment).where(Payment.external_payment_id == payment_intent_id).with_for_update()
    )
    if payment is None or payment.status is not PaymentStatus.SUCCESSFUL:
        return
    payment.status = PaymentStatus.REFUNDED
    order = await _locked_order(db, payment.order_id)
    if order is not None:
        order.status = OrderStatus.CANCELED
    await db.commit()


async def handle_charge_refunded(db: AsyncSession, event: WebhookEvent) -> None:
    if event.refunded and event.payment_intent_id:
        await _mark_refunded(db, event.payment_intent_id)


async def process_event(
    db: AsyncSession, event: WebhookEvent, gateway: PaymentGateway
) -> PaidOrder | None:
    if event.type == "checkout.session.completed":
        return await handle_checkout_completed(db, event, gateway)
    if event.type == "checkout.session.expired":
        await handle_checkout_expired(db, event)
    if event.type == "charge.refunded":
        await handle_charge_refunded(db, event)
    return None


async def refund_order(
    db: AsyncSession, gateway: PaymentGateway, user: User, order_id: int
) -> Order:
    order = await get_own_order(db, user, order_id)
    if order.status is not OrderStatus.PAID:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only paid orders can be refunded; this order is {order.status.value}",
        )
    payment = await db.scalar(
        select(Payment).where(
            Payment.order_id == order.id, Payment.status == PaymentStatus.SUCCESSFUL
        )
    )
    if payment is None or not payment.external_payment_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "No refundable payment found for this order")
    try:
        await gateway.refund_payment(
            payment_intent_id=payment.external_payment_id,
            idempotency_key=f"refund-payment-{payment.id}",
        )
    except PaymentGatewayError:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Payment provider error, please try again later"
        )
    await _mark_refunded(db, payment.external_payment_id)
    await db.refresh(order)
    return order


async def build_payment_responses(
    db: AsyncSession, payments: list[Payment]
) -> list[PaymentResponse]:
    if not payments:
        return []
    rows = await db.execute(
        select(PaymentItem.payment_id, OrderItem.movie_id, Movie.name, PaymentItem.price_at_payment)
        .join(OrderItem, OrderItem.id == PaymentItem.order_item_id)
        .join(Movie, Movie.id == OrderItem.movie_id)
        .where(PaymentItem.payment_id.in_([payment.id for payment in payments]))
        .order_by(PaymentItem.id)
    )
    items: dict[int, list[PaymentItemResponse]] = defaultdict(list)
    for payment_id, movie_id, name, price in rows:
        items[payment_id].append(
            PaymentItemResponse(movie_id=movie_id, name=name, price_at_payment=price)
        )
    return [
        PaymentResponse(
            id=payment.id,
            user_id=payment.user_id,
            order_id=payment.order_id,
            created_at=payment.created_at,
            amount=payment.amount,
            status=payment.status,
            external_payment_id=payment.external_payment_id,
            items=items[payment.id],
        )
        for payment in payments
    ]


async def list_payments(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    user_id: int | None = None,
    payment_status: PaymentStatus | None = None,
    created_from: date | None = None,
    created_to: date | None = None,
) -> PaymentListResponse:
    conditions = []
    if user_id is not None:
        conditions.append(Payment.user_id == user_id)
    if payment_status is not None:
        conditions.append(Payment.status == payment_status)
    if created_from is not None:
        conditions.append(Payment.created_at >= day_start(created_from))
    if created_to is not None:
        conditions.append(Payment.created_at < day_start(created_to + timedelta(days=1)))

    total = await db.scalar(select(func.count()).select_from(Payment).where(*conditions)) or 0
    payments = list(
        (
            await db.scalars(
                select(Payment)
                .where(*conditions)
                .order_by(Payment.created_at.desc(), Payment.id.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
        ).all()
    )
    return PaymentListResponse(
        items=await build_payment_responses(db, payments),
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size),
    )

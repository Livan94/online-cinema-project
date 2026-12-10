import json
from decimal import Decimal

from sqlalchemy import select

from src.models import Cart, CartItem, Order, OrderStatus, Payment, PaymentStatus
from src.services.payment_gateway import PaymentGatewayError
from tests.helpers import add_to_cart, insert_order, me_id

URL = "/api/v1/payments/webhook"


def event(
    type_,
    order_id,
    session_id="cs_test_1",
    pi="pi_test_1",
    payment_status="paid",
    amount_total=None,
) -> dict:
    return {
        "type": type_,
        "data": {
            "object": {
                "id": session_id,
                "payment_status": payment_status,
                "payment_intent": pi,
                "amount_total": amount_total,
                "metadata": {"order_id": str(order_id)},
            }
        },
    }


async def send(client, payload: dict, signature: str = "valid"):
    return await client.post(
        URL,
        content=json.dumps(payload),
        headers={"Stripe-Signature": signature, "Content-Type": "application/json"},
    )


async def pending_order(client, headers, *movie_ids) -> dict:
    await add_to_cart(client, headers, *movie_ids)
    response = await client.post("/api/v1/orders", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def cents(order: dict) -> int:
    return int(Decimal(order["total_amount"]) * 100)


async def payments_of(session_maker, order_id: int) -> list[Payment]:
    async with session_maker() as session:
        result = await session.scalars(select(Payment).where(Payment.order_id == order_id))
        payments = list(result)
        for payment in payments:
            await session.refresh(payment, ["items"])
        return payments


async def order_status(session_maker, order_id: int) -> OrderStatus:
    async with session_maker() as session:
        return await session.scalar(select(Order.status).where(Order.id == order_id))


async def cart_movie_ids(session_maker, user_id: int) -> set[int]:
    async with session_maker() as session:
        rows = await session.scalars(
            select(CartItem.movie_id)
            .join(Cart, Cart.id == CartItem.cart_id)
            .where(Cart.user_id == user_id)
        )
        return set(rows)


async def test_completed_payment_marks_order_paid_and_records_payment(
    client, movie_ids, user_headers, session_maker, sent_emails
):
    order = await pending_order(
        client, user_headers, movie_ids["Inception"], movie_ids["Pulp Fiction"]
    )

    response = await send(client, event("checkout.session.completed", order["id"]))

    assert response.status_code == 200
    assert await order_status(session_maker, order["id"]) is OrderStatus.PAID
    (payment,) = await payments_of(session_maker, order["id"])
    assert payment.status is PaymentStatus.SUCCESSFUL
    assert payment.external_payment_id == "pi_test_1"
    assert payment.amount == Decimal(order["total_amount"])
    assert sorted(item.price_at_payment for item in payment.items) == [
        Decimal("7.00"),
        Decimal("9.99"),
    ]
    assert len(sent_emails) == 1
    assert "user@example.com" in str(sent_emails[0])


async def test_matching_stripe_amount_marks_order_paid(
    client, movie_ids, user_headers, session_maker
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])

    await send(client, event("checkout.session.completed", order["id"], amount_total=cents(order)))

    assert await order_status(session_maker, order["id"]) is OrderStatus.PAID
    (payment,) = await payments_of(session_maker, order["id"])
    assert payment.status is PaymentStatus.SUCCESSFUL
    assert payment.amount == Decimal(order["total_amount"])


async def test_amount_mismatch_refunds_and_keeps_order_pending(
    client, movie_ids, user_headers, session_maker, sent_emails, payment_gateway
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    wrong_amount = cents(order) + 100

    response = await send(
        client, event("checkout.session.completed", order["id"], amount_total=wrong_amount)
    )

    assert response.status_code == 200
    assert await order_status(session_maker, order["id"]) is OrderStatus.PENDING
    (payment,) = await payments_of(session_maker, order["id"])
    assert payment.status is PaymentStatus.REFUNDED
    assert payment.external_payment_id == "pi_test_1"
    assert payment.amount == Decimal(wrong_amount) / 100
    assert payment.items == []
    assert payment_gateway.refunds == [
        {"payment_intent_id": "pi_test_1", "idempotency_key": "amount-mismatch-pi_test_1"}
    ]
    assert sent_emails == []


async def test_amount_mismatch_keeps_movies_in_cart(client, movie_ids, user_headers, session_maker):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    await add_to_cart(client, user_headers, movie_ids["Pulp Fiction"])

    await send(
        client,
        event("checkout.session.completed", order["id"], amount_total=cents(order) + 100),
    )

    remaining = await cart_movie_ids(session_maker, await me_id(client, user_headers))
    assert movie_ids["Pulp Fiction"] in remaining


async def test_amount_mismatch_webhook_is_idempotent(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    payload = event("checkout.session.completed", order["id"], amount_total=cents(order) + 100)

    assert (await send(client, payload)).status_code == 200
    assert (await send(client, payload)).status_code == 200

    assert len(await payments_of(session_maker, order["id"])) == 1
    assert len(payment_gateway.refunds) == 1


async def test_failed_mismatch_refund_asks_stripe_to_retry(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    payload = event("checkout.session.completed", order["id"], amount_total=cents(order) + 100)
    payment_gateway.refund_error = PaymentGatewayError("boom")

    response = await send(client, payload)

    assert response.status_code == 502
    assert await payments_of(session_maker, order["id"]) == []
    assert await order_status(session_maker, order["id"]) is OrderStatus.PENDING

    payment_gateway.refund_error = None
    assert (await send(client, payload)).status_code == 200
    (payment,) = await payments_of(session_maker, order["id"])
    assert payment.status is PaymentStatus.REFUNDED


async def test_paid_movies_are_removed_from_cart(client, movie_ids, user_headers, session_maker):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    await add_to_cart(client, user_headers, movie_ids["Pulp Fiction"])

    await send(client, event("checkout.session.completed", order["id"]))

    remaining = await cart_movie_ids(session_maker, await me_id(client, user_headers))
    assert movie_ids["Inception"] not in remaining
    assert movie_ids["Pulp Fiction"] in remaining


async def test_duplicate_webhook_is_idempotent(
    client, movie_ids, user_headers, session_maker, sent_emails
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    payload = event("checkout.session.completed", order["id"])

    assert (await send(client, payload)).status_code == 200
    assert (await send(client, payload)).status_code == 200

    assert len(await payments_of(session_maker, order["id"])) == 1
    assert len(sent_emails) == 1


async def test_unpaid_session_is_ignored(client, movie_ids, user_headers, session_maker):
    order = await pending_order(client, user_headers, movie_ids["Inception"])

    await send(client, event("checkout.session.completed", order["id"], payment_status="unpaid"))

    assert await order_status(session_maker, order["id"]) is OrderStatus.PENDING
    assert await payments_of(session_maker, order["id"]) == []


async def test_payment_for_canceled_order_still_marks_it_paid(
    client, movie_ids, user_headers, session_maker
):
    user_id = await me_id(client, user_headers)
    order_id = await insert_order(
        session_maker, user_id, [movie_ids["Inception"]], OrderStatus.CANCELED
    )

    await send(client, event("checkout.session.completed", order_id))

    assert await order_status(session_maker, order_id) is OrderStatus.PAID


async def test_second_payment_for_paid_order_is_refunded_not_recorded(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    await send(client, event("checkout.session.completed", order["id"]))

    await send(
        client,
        event("checkout.session.completed", order["id"], session_id="cs_test_2", pi="pi_test_2"),
    )

    assert len(await payments_of(session_maker, order["id"])) == 1
    assert payment_gateway.refunds == [
        {"payment_intent_id": "pi_test_2", "idempotency_key": "duplicate-pi_test_2"}
    ]


async def test_failed_duplicate_refund_asks_stripe_to_retry(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    await send(client, event("checkout.session.completed", order["id"]))
    payment_gateway.refund_error = PaymentGatewayError("boom")

    response = await send(
        client,
        event("checkout.session.completed", order["id"], session_id="cs_test_2", pi="pi_test_2"),
    )

    assert response.status_code == 502
    assert len(await payments_of(session_maker, order["id"])) == 1


async def test_expired_session_records_canceled_payment(
    client, movie_ids, user_headers, session_maker, sent_emails
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    payload = event("checkout.session.expired", order["id"], pi=None, payment_status="unpaid")

    await send(client, payload)
    await send(client, payload)

    (payment,) = await payments_of(session_maker, order["id"])
    assert payment.status is PaymentStatus.CANCELED
    assert payment.external_payment_id == "cs_test_1"
    assert payment.items == []
    assert await order_status(session_maker, order["id"]) is OrderStatus.PENDING
    assert sent_emails == []


async def test_expired_session_of_paid_order_is_ignored(
    client, movie_ids, user_headers, session_maker
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    await send(client, event("checkout.session.completed", order["id"]))

    await send(
        client,
        event(
            "checkout.session.expired",
            order["id"],
            session_id="cs_old",
            pi=None,
            payment_status="unpaid",
        ),
    )

    payments = await payments_of(session_maker, order["id"])
    assert [p.status for p in payments] == [PaymentStatus.SUCCESSFUL]


async def test_unknown_order_and_unknown_event_are_acknowledged(client, session_maker):
    assert (await send(client, event("checkout.session.completed", 9999))).status_code == 200
    assert (await send(client, event("charge.succeeded", 1))).status_code == 200
    assert await payments_of(session_maker, 9999) == []


async def test_invalid_or_missing_signature_is_rejected(
    client, movie_ids, user_headers, session_maker
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    payload = event("checkout.session.completed", order["id"])

    assert (await send(client, payload, signature="bad")).status_code == 400
    missing = await client.post(URL, content=json.dumps(payload))
    assert missing.status_code == 400
    assert await order_status(session_maker, order["id"]) is OrderStatus.PENDING

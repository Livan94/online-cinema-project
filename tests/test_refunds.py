import json

import pytest
from sqlalchemy import select

from src.models import Order, OrderStatus, Payment, PaymentStatus
from tests.helpers import add_to_cart, insert_order, insert_payment, me_id

WEBHOOK_URL = "/api/v1/payments/webhook"


def refund_url(order_id: int) -> str:
    return f"/api/v1/orders/{order_id}/refund"


async def paid_order(client, headers, session_maker, movie_id, external_id="pi_test_1"):
    user_id = await me_id(client, headers)
    order_id = await insert_order(session_maker, user_id, [movie_id], OrderStatus.PAID)
    payment_id = await insert_payment(
        session_maker, user_id, order_id, PaymentStatus.SUCCESSFUL, external_id=external_id
    )
    return order_id, payment_id


async def states(session_maker, order_id: int, payment_id: int):
    async with session_maker() as session:
        order_status = await session.scalar(select(Order.status).where(Order.id == order_id))
        payment_status = await session.scalar(
            select(Payment.status).where(Payment.id == payment_id)
        )
    return order_status, payment_status


def charge_refunded(payment_intent: str, refunded: bool = True) -> dict:
    return {
        "type": "charge.refunded",
        "data": {
            "object": {"id": "ch_test_1", "payment_intent": payment_intent, "refunded": refunded}
        },
    }


async def send_webhook(client, payload: dict):
    return await client.post(
        WEBHOOK_URL,
        content=json.dumps(payload),
        headers={"Stripe-Signature": "valid", "Content-Type": "application/json"},
    )


async def test_refund_requires_authentication(client):
    assert (await client.post(refund_url(1))).status_code in (401, 403)


async def test_refund_cancels_order_and_marks_payment_refunded(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    order_id, payment_id = await paid_order(
        client, user_headers, session_maker, movie_ids["Inception"]
    )

    response = await client.post(refund_url(order_id), headers=user_headers)

    assert response.status_code == 200
    assert response.json()["status"] == "canceled"
    assert payment_gateway.refunds == [
        {"payment_intent_id": "pi_test_1", "idempotency_key": f"refund-payment-{payment_id}"}
    ]
    assert await states(session_maker, order_id, payment_id) == (
        OrderStatus.CANCELED,
        PaymentStatus.REFUNDED,
    )


async def test_refunded_movie_leaves_purchases_and_can_be_bought_again(
    client, movie_ids, user_headers, session_maker
):
    order_id, _ = await paid_order(client, user_headers, session_maker, movie_ids["Inception"])

    await client.post(refund_url(order_id), headers=user_headers)

    purchases = (await client.get("/api/v1/purchases", headers=user_headers)).json()
    assert purchases["items"] == []
    await add_to_cart(client, user_headers, movie_ids["Inception"])


@pytest.mark.parametrize("order_status", [OrderStatus.PENDING, OrderStatus.CANCELED])
async def test_only_paid_orders_can_be_refunded(
    client, movie_ids, user_headers, session_maker, payment_gateway, order_status
):
    user_id = await me_id(client, user_headers)
    order_id = await insert_order(session_maker, user_id, [movie_ids["Inception"]], order_status)

    response = await client.post(refund_url(order_id), headers=user_headers)

    assert response.status_code == 409
    assert payment_gateway.refunds == []


async def test_paid_order_without_payment_cannot_be_refunded(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    user_id = await me_id(client, user_headers)
    order_id = await insert_order(session_maker, user_id, [movie_ids["Inception"]])

    response = await client.post(refund_url(order_id), headers=user_headers)

    assert response.status_code == 409
    assert payment_gateway.refunds == []


async def test_refund_foreign_or_unknown_order_returns_404(
    client, movie_ids, user_headers, other_headers, session_maker
):
    order_id, _ = await paid_order(client, user_headers, session_maker, movie_ids["Inception"])

    assert (await client.post(refund_url(order_id), headers=other_headers)).status_code == 404
    assert (await client.post(refund_url(999), headers=user_headers)).status_code == 404


async def test_gateway_error_keeps_order_paid(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    from src.services.payment_gateway import PaymentGatewayError

    order_id, payment_id = await paid_order(
        client, user_headers, session_maker, movie_ids["Inception"]
    )
    payment_gateway.refund_error = PaymentGatewayError("boom")

    response = await client.post(refund_url(order_id), headers=user_headers)

    assert response.status_code == 502
    assert await states(session_maker, order_id, payment_id) == (
        OrderStatus.PAID,
        PaymentStatus.SUCCESSFUL,
    )


async def test_second_refund_is_rejected(
    client, movie_ids, user_headers, session_maker, payment_gateway
):
    order_id, _ = await paid_order(client, user_headers, session_maker, movie_ids["Inception"])

    first = await client.post(refund_url(order_id), headers=user_headers)
    second = await client.post(refund_url(order_id), headers=user_headers)

    assert (first.status_code, second.status_code) == (200, 409)
    assert len(payment_gateway.refunds) == 1


async def test_refund_made_in_stripe_dashboard_is_synced_by_webhook(
    client, movie_ids, user_headers, session_maker
):
    order_id, payment_id = await paid_order(
        client, user_headers, session_maker, movie_ids["Inception"]
    )

    assert (await send_webhook(client, charge_refunded("pi_test_1"))).status_code == 200
    assert (await send_webhook(client, charge_refunded("pi_test_1"))).status_code == 200

    assert await states(session_maker, order_id, payment_id) == (
        OrderStatus.CANCELED,
        PaymentStatus.REFUNDED,
    )


async def test_partial_or_unknown_refund_events_are_ignored(
    client, movie_ids, user_headers, session_maker
):
    order_id, payment_id = await paid_order(
        client, user_headers, session_maker, movie_ids["Inception"]
    )

    await send_webhook(client, charge_refunded("pi_test_1", refunded=False))
    unknown = await send_webhook(client, charge_refunded("pi_unknown"))

    assert unknown.status_code == 200
    assert await states(session_maker, order_id, payment_id) == (
        OrderStatus.PAID,
        PaymentStatus.SUCCESSFUL,
    )

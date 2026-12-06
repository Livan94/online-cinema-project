import pytest

from src.config import settings
from src.dependencies import get_payment_gateway
from src.main import app
from src.models import OrderStatus
from src.services.payment_gateway import PaymentGatewayError
from tests.helpers import add_to_cart, insert_order, me_id


async def pending_order(client, headers, *movie_ids) -> dict:
    await add_to_cart(client, headers, *movie_ids)
    response = await client.post("/api/v1/orders", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def pay_url(order_id: int) -> str:
    return f"/api/v1/orders/{order_id}/pay"


async def test_pay_requires_authentication(client):
    assert (await client.post(pay_url(1))).status_code in (401, 403)


async def test_pay_returns_checkout_url_and_sends_items_to_gateway(
    client, movie_ids, user_headers, payment_gateway
):
    order = await pending_order(
        client, user_headers, movie_ids["Inception"], movie_ids["Pulp Fiction"]
    )

    response = await client.post(pay_url(order["id"]), headers=user_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["checkout_url"] == "https://checkout.stripe.test/cs_test_123"
    assert body["order_id"] == order["id"]
    assert body["price_changed"] is False
    assert body["total_amount"] == "16.99"
    call = payment_gateway.calls[0]
    assert call["order_id"] == order["id"]
    assert call["user_id"] == await me_id(client, user_headers)
    assert call["customer_email"] == "user@example.com"
    assert [(i.name, i.unit_amount) for i in call["items"]] == [
        ("Inception", 999),
        ("Pulp Fiction", 700),
    ]


async def test_price_change_is_revalidated_before_payment(
    client, movie_ids, user_headers, moderator_headers, payment_gateway
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    await client.patch(
        f"/api/v1/movies/{movie_ids['Inception']}",
        json={"price": "12.00"},
        headers=moderator_headers,
    )

    response = await client.post(pay_url(order["id"]), headers=user_headers)

    assert response.status_code == 200
    assert response.json()["price_changed"] is True
    assert response.json()["total_amount"] == "12.00"
    assert payment_gateway.calls[0]["items"][0].unit_amount == 1200
    stored = (await client.get(f"/api/v1/orders/{order['id']}", headers=user_headers)).json()
    assert stored["total_amount"] == "12.00"
    assert stored["items"][0]["price_at_order"] == "12.00"


async def test_pay_foreign_or_unknown_order_returns_404(
    client, movie_ids, user_headers, other_headers
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    assert (await client.post(pay_url(order["id"]), headers=other_headers)).status_code == 404
    assert (await client.post(pay_url(999), headers=user_headers)).status_code == 404


@pytest.mark.parametrize("order_status", [OrderStatus.PAID, OrderStatus.CANCELED])
async def test_only_pending_orders_can_be_paid(
    client, movie_ids, user_headers, session_maker, order_status
):
    user_id = await me_id(client, user_headers)
    order_id = await insert_order(session_maker, user_id, [movie_ids["Inception"]], order_status)

    response = await client.post(pay_url(order_id), headers=user_headers)

    assert response.status_code == 409


async def test_order_with_movie_purchased_meanwhile_cannot_be_paid(
    client, movie_ids, user_headers, session_maker
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    user_id = await me_id(client, user_headers)
    await insert_order(session_maker, user_id, [movie_ids["Inception"]], OrderStatus.PAID)

    response = await client.post(pay_url(order["id"]), headers=user_headers)

    assert response.status_code == 409
    assert "Inception" in response.json()["detail"]


async def test_order_whose_movies_were_deleted_cannot_be_paid(
    client, movie_ids, user_headers, moderator_headers
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    await client.delete(
        f"/api/v1/movies/{movie_ids['Inception']}",
        params={"force": True},
        headers=moderator_headers,
    )

    response = await client.post(pay_url(order["id"]), headers=user_headers)

    assert response.status_code == 409


async def test_zero_total_cannot_be_paid(client, movie_ids, user_headers, moderator_headers):
    await client.patch(
        f"/api/v1/movies/{movie_ids['Inception']}",
        json={"price": "0.00"},
        headers=moderator_headers,
    )
    order = await pending_order(client, user_headers, movie_ids["Inception"])

    response = await client.post(pay_url(order["id"]), headers=user_headers)

    assert response.status_code == 400


async def test_payment_provider_error_returns_502(
    client, movie_ids, user_headers, payment_gateway
):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    payment_gateway.error = PaymentGatewayError("boom")

    response = await client.post(pay_url(order["id"]), headers=user_headers)

    assert response.status_code == 502


async def test_payments_not_configured_returns_503(client, movie_ids, user_headers, monkeypatch):
    order = await pending_order(client, user_headers, movie_ids["Inception"])
    app.dependency_overrides.pop(get_payment_gateway)
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "")

    response = await client.post(pay_url(order["id"]), headers=user_headers)

    assert response.status_code == 503


async def test_success_and_cancel_pages(client):
    success = await client.get("/api/v1/payments/success", params={"session_id": "cs_test"})
    cancel = await client.get("/api/v1/payments/cancel")
    assert success.status_code == 200 and cancel.status_code == 200

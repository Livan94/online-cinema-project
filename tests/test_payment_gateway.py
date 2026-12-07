import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import pytest
import stripe

from src.services.payment_gateway import (
    CheckoutItem,
    PaymentGatewayError,
    StripeGateway,
    parse_event,
)

SECRET = "whsec_test"


def make_gateway(secret: str = SECRET) -> StripeGateway:
    return StripeGateway("sk_test_x", "usd", "http://localhost:8000", secret)


def signed(payload: bytes, secret: str = SECRET) -> str:
    ts = int(time.time())
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def completed_payload(order_id: int = 7) -> bytes:
    return json.dumps(
        {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_test_1",
                    "payment_status": "paid",
                    "payment_intent": "pi_test_1",
                    "amount_total": 999,
                    "metadata": {"order_id": str(order_id)},
                }
            },
        }
    ).encode()


def test_valid_signature_is_parsed():
    payload = completed_payload()
    event = make_gateway().parse_webhook(payload, signed(payload))
    assert (event.order_id, event.paid, event.payment_intent_id) == (7, True, "pi_test_1")
    assert event.amount_total == 999


def test_wrong_secret_is_rejected():
    payload = completed_payload()
    with pytest.raises(PaymentGatewayError):
        make_gateway().parse_webhook(payload, signed(payload, "whsec_other"))


def test_missing_webhook_secret_is_rejected():
    payload = completed_payload()
    with pytest.raises(PaymentGatewayError):
        make_gateway("").parse_webhook(payload, signed(payload))


class FakeSessions:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.params: dict | None = None

    async def create_async(self, params: dict):
        if self.error:
            raise self.error
        self.params = params
        return SimpleNamespace(id="cs_test_1", url="https://stripe.test")


def gateway_with(sessions: FakeSessions) -> StripeGateway:
    gateway = make_gateway()
    gateway._client = SimpleNamespace(
        v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions))
    )
    return gateway


async def test_create_checkout_session_sends_expected_params():
    sessions = FakeSessions()
    session = await gateway_with(sessions).create_checkout_session(
        order_id=7, user_id=3, customer_email="a@b.com", items=[CheckoutItem("Inception", 999)]
    )
    params = sessions.params
    assert session.id == "cs_test_1"
    assert params["mode"] == "payment"
    assert params["line_items"][0]["price_data"]["unit_amount"] == 999
    assert params["client_reference_id"] == "7"
    assert params["metadata"] == {"order_id": "7", "user_id": "3"}
    assert params["payment_intent_data"]["metadata"] == {"order_id": "7", "user_id": "3"}
    assert params["success_url"].endswith("session_id={CHECKOUT_SESSION_ID}")


async def test_stripe_error_becomes_gateway_error():
    gateway = gateway_with(FakeSessions(stripe.StripeError("boom")))
    with pytest.raises(PaymentGatewayError):
        await gateway.create_checkout_session(
            order_id=1, user_id=1, customer_email="a@b.com", items=[CheckoutItem("X", 100)]
        )


class FakeRefunds:
    def __init__(self, result=None, error=None) -> None:
        self.result = result or SimpleNamespace(id="re_test_1", status="succeeded")
        self.error = error
        self.params = None
        self.options = None

    async def create_async(self, params: dict, options: dict | None = None):
        self.params, self.options = params, options
        if self.error:
            raise self.error
        return self.result


def gateway_with_refunds(refunds: FakeRefunds) -> StripeGateway:
    gateway = make_gateway()
    gateway._client = SimpleNamespace(v1=SimpleNamespace(refunds=refunds))
    return gateway


async def test_refund_sends_payment_intent_and_idempotency_key():
    refunds = FakeRefunds()

    result = await gateway_with_refunds(refunds).refund_payment(
        payment_intent_id="pi_test_1", idempotency_key="key-1"
    )

    assert (result.id, result.status) == ("re_test_1", "succeeded")
    assert refunds.params == {"payment_intent": "pi_test_1"}
    assert refunds.options == {"idempotency_key": "key-1"}


async def test_already_refunded_charge_counts_as_success():
    error = stripe.InvalidRequestError("already refunded", None, code="charge_already_refunded")

    result = await gateway_with_refunds(FakeRefunds(error=error)).refund_payment(
        payment_intent_id="pi_test_1", idempotency_key="key-1"
    )

    assert result.status == "succeeded"


@pytest.mark.parametrize(
    "error, result",
    [
        (stripe.InvalidRequestError("bad request", None, code="other"), None),
        (stripe.StripeError("boom"), None),
        (None, SimpleNamespace(id="re_1", status="failed")),
    ],
)
async def test_refund_failures_become_gateway_errors(error, result):
    gateway = gateway_with_refunds(FakeRefunds(result=result, error=error))
    with pytest.raises(PaymentGatewayError):
        await gateway.refund_payment(payment_intent_id="pi_test_1", idempotency_key="key-1")


def test_charge_refunded_event_is_parsed():
    event = parse_event(
        {
            "type": "charge.refunded",
            "data": {"object": {"id": "ch_1", "payment_intent": "pi_1", "refunded": True}},
        }
    )
    assert (event.type, event.payment_intent_id, event.refunded) == (
        "charge.refunded",
        "pi_1",
        True,
    )


async def test_checkout_session_without_url_is_an_error():
    class NoUrlSessions:
        async def create_async(self, params: dict):
            return SimpleNamespace(id="cs_test_1", url=None)

    gateway = gateway_with(NoUrlSessions())

    with pytest.raises(PaymentGatewayError):
        await gateway.create_checkout_session(
            order_id=1, user_id=1, customer_email="a@b.com", items=[CheckoutItem("X", 100)]
        )

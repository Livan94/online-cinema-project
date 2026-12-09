import json
import time
from dataclasses import dataclass
from typing import Protocol

import stripe


class PaymentGatewayError(Exception):
    pass


@dataclass(frozen=True)
class CheckoutItem:
    name: str
    unit_amount: int  # minor currency units, e.g. cents


@dataclass(frozen=True)
class CheckoutSession:
    id: str
    url: str


@dataclass(frozen=True)
class WebhookEvent:
    type: str
    session_id: str | None
    order_id: int | None
    payment_intent_id: str | None
    paid: bool
    amount_total: int | None
    refunded: bool = False


@dataclass(frozen=True)
class RefundResult:
    id: str | None
    status: str


def parse_event(data: dict) -> WebhookEvent:
    obj = data.get("data", {}).get("object", {})
    raw_order_id = str((obj.get("metadata") or {}).get("order_id", ""))
    return WebhookEvent(
        type=data.get("type", ""),
        session_id=obj.get("id"),
        order_id=int(raw_order_id) if raw_order_id.isdigit() else None,
        payment_intent_id=obj.get("payment_intent"),
        paid=obj.get("payment_status") == "paid",
        amount_total=obj.get("amount_total"),
        refunded=obj.get("refunded") is True,
    )


class PaymentGateway(Protocol):
    async def create_checkout_session(
        self, *, order_id: int, user_id: int, customer_email: str, items: list[CheckoutItem]
    ) -> CheckoutSession: ...

    def parse_webhook(self, payload: bytes, signature: str) -> WebhookEvent: ...

    async def refund_payment(
        self, *, payment_intent_id: str, idempotency_key: str
    ) -> RefundResult: ...


class StripeGateway:
    SESSION_TTL_SECONDS = 3600

    def __init__(
        self, api_key: str, currency: str, base_url: str, webhook_secret: str = ""
    ) -> None:
        self._client = stripe.StripeClient(api_key)
        self._currency = currency
        self._base_url = base_url.rstrip("/")
        self._webhook_secret = webhook_secret

    async def create_checkout_session(
        self, *, order_id: int, user_id: int, customer_email: str, items: list[CheckoutItem]
    ) -> CheckoutSession:
        metadata = {"order_id": str(order_id), "user_id": str(user_id)}
        try:
            session = await self._client.v1.checkout.sessions.create_async(
                params={
                    "mode": "payment",
                    "line_items": [
                        {
                            "quantity": 1,
                            "price_data": {
                                "currency": self._currency,
                                "unit_amount": item.unit_amount,
                                "product_data": {"name": item.name},
                            },
                        }
                        for item in items
                    ],
                    "customer_email": customer_email,
                    "client_reference_id": str(order_id),
                    "metadata": metadata,
                    "payment_intent_data": {"metadata": metadata},
                    "success_url": (
                        f"{self._base_url}/api/v1/payments/success"
                        "?session_id={CHECKOUT_SESSION_ID}"
                    ),
                    "cancel_url": f"{self._base_url}/api/v1/payments/cancel",
                    "expires_at": int(time.time()) + self.SESSION_TTL_SECONDS,
                }
            )
        except stripe.StripeError as exc:
            raise PaymentGatewayError(str(exc)) from exc
        if session.url is None:
            raise PaymentGatewayError("Stripe returned a checkout session without a URL")
        return CheckoutSession(id=session.id, url=session.url)

    def parse_webhook(self, payload: bytes, signature: str) -> WebhookEvent:
        if not self._webhook_secret:
            raise PaymentGatewayError("Webhook secret is not configured")
        try:
            stripe.Webhook.construct_event(payload, signature, self._webhook_secret)
        except (ValueError, stripe.SignatureVerificationError) as exc:
            raise PaymentGatewayError("Invalid webhook signature") from exc
        return parse_event(json.loads(payload))

    async def refund_payment(self, *, payment_intent_id: str, idempotency_key: str) -> RefundResult:
        try:
            refund = await self._client.v1.refunds.create_async(
                params={"payment_intent": payment_intent_id},
                options={"idempotency_key": idempotency_key},
            )
        except stripe.InvalidRequestError as exc:
            if exc.code == "charge_already_refunded":
                return RefundResult(id=None, status="succeeded")
            raise PaymentGatewayError(str(exc)) from exc
        except stripe.StripeError as exc:
            raise PaymentGatewayError(str(exc)) from exc
        if refund.status not in ("succeeded", "pending"):
            raise PaymentGatewayError(f"Refund was not accepted: {refund.status}")
        return RefundResult(id=refund.id, status=refund.status)

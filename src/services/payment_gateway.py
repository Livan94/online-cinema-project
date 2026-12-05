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


class PaymentGateway(Protocol):
    async def create_checkout_session(
        self, *, order_id: int, user_id: int, customer_email: str, items: list[CheckoutItem]
    ) -> CheckoutSession: ...


class StripeGateway:
    SESSION_TTL_SECONDS = 3600

    def __init__(self, api_key: str, currency: str, base_url: str) -> None:
        self._client = stripe.StripeClient(api_key)
        self._currency = currency
        self._base_url = base_url.rstrip("/")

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
        return CheckoutSession(id=session.id, url=session.url)

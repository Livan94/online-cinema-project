from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models import PaymentStatus


class WebhookAck(BaseModel):
    received: bool = True


class PaymentItemResponse(BaseModel):
    movie_id: int
    name: str
    price_at_payment: Decimal


class PaymentResponse(BaseModel):
    id: int
    user_id: int
    order_id: int
    created_at: datetime
    amount: Decimal
    status: PaymentStatus
    external_payment_id: str | None
    items: list[PaymentItemResponse]


class PaymentListResponse(BaseModel):
    items: list[PaymentResponse]
    total: int
    page: int
    page_size: int
    pages: int


class PaymentListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    status: PaymentStatus | None = None


class AdminPaymentListParams(PaymentListParams):
    user_id: int | None = None
    created_from: date | None = Field(default=None, description="Inclusive, UTC")
    created_to: date | None = Field(default=None, description="Inclusive, UTC")

    @model_validator(mode="after")
    def check_dates(self) -> "AdminPaymentListParams":
        if self.created_from and self.created_to and self.created_from > self.created_to:
            raise ValueError("created_from must not exceed created_to")
        return self

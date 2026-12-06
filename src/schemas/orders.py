from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models import OrderStatus


class OrderItemResponse(BaseModel):
    movie_id: int
    name: str
    price_at_order: Decimal


class OrderResponse(BaseModel):
    id: int
    user_id: int
    status: OrderStatus
    created_at: datetime
    total_amount: Decimal
    items: list[OrderItemResponse]


class ExcludedMovie(BaseModel):
    movie_id: int
    name: str
    reason: str


class OrderCreatedResponse(OrderResponse):
    excluded_movies: list[ExcludedMovie] = []


class OrderListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    status: OrderStatus | None = None


class AdminOrderListParams(OrderListParams):
    user_id: int | None = None
    created_from: date | None = Field(default=None, description="Inclusive, UTC")
    created_to: date | None = Field(default=None, description="Inclusive, UTC")

    @model_validator(mode="after")
    def check_dates(self) -> "AdminOrderListParams":
        if self.created_from and self.created_to and self.created_from > self.created_to:
            raise ValueError("created_from must not exceed created_to")
        return self


class OrderListResponse(BaseModel):
    items: list[OrderResponse]
    total: int
    page: int
    page_size: int
    pages: int


class PaymentSessionResponse(BaseModel):
    order_id: int
    checkout_url: str
    total_amount: Decimal
    price_changed: bool

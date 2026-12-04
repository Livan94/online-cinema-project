from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from src.schemas.movies import NamedResponse


class AddToCartRequest(BaseModel):
    movie_id: int


class CartItemResponse(BaseModel):
    movie_id: int
    name: str
    year: int
    price: Decimal
    genres: list[NamedResponse]
    added_at: datetime


class CartResponse(BaseModel):
    items: list[CartItemResponse]
    items_count: int
    total_price: Decimal

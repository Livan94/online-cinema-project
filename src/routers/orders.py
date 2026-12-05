from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import get_current_user
from src.models import User
from src.schemas.orders import (
    OrderCreatedResponse,
    OrderListParams,
    OrderListResponse,
    OrderResponse,
)
from src.services import orders as service

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post(
    "",
    response_model=OrderCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Place an order from the cart",
    responses={
        400: {"description": "Cart is empty or no movies are available for purchase"},
        409: {"description": "Some movies are already in a pending order"},
    },
)
async def create_order(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> OrderCreatedResponse:
    """Creates a `pending` order for all movies in the cart with their current prices."""
    order, excluded = await service.create_order_from_cart(db, user)
    [response] = await service.build_order_responses(db, [order])
    return OrderCreatedResponse(**response.model_dump(), excluded_movies=excluded)


@router.get("", response_model=OrderListResponse, summary="List my orders")
async def list_orders(
    params: Annotated[OrderListParams, Query()],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderListResponse:
    """Newest first, with date, movies, total amount and status. Optional `status` filter."""
    return await service.list_orders(
        db,
        page=params.page,
        page_size=params.page_size,
        user_id=user.id,
        order_status=params.status,
    )


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Get one of my orders",
    responses={404: {"description": "Order not found"}},
)
async def get_order(
    order_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    order = await service.get_own_order(db, user, order_id)
    [response] = await service.build_order_responses(db, [order])
    return response


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel an unpaid order",
    responses={
        404: {"description": "Order not found"},
        409: {"description": "Order is paid (use a refund) or already canceled"},
    },
)
async def cancel_order(
    order_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Only `pending` orders can be canceled. Paid orders require a refund request."""
    order = await service.cancel_order(db, user, order_id)
    [response] = await service.build_order_responses(db, [order])
    return response

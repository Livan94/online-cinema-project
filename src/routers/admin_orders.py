from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import require_role
from src.models import UserGroupEnum
from src.schemas.orders import AdminOrderListParams, OrderListResponse
from src.services import orders as service

router = APIRouter(
    prefix="/admin/orders",
    tags=["admin"],
    dependencies=[Depends(require_role(UserGroupEnum.MODERATOR))],
)


@router.get("", response_model=OrderListResponse, summary="List all orders (moderator)")
async def list_all_orders(
    params: Annotated[AdminOrderListParams, Query()],
    db: AsyncSession = Depends(get_db),
) -> OrderListResponse:
    """Filters: `user_id`, `status`, `created_from` / `created_to`. Newest first."""
    return await service.list_orders(
        db,
        page=params.page,
        page_size=params.page_size,
        user_id=params.user_id,
        order_status=params.status,
        created_from=params.created_from,
        created_to=params.created_to,
    )

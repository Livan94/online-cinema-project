from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import require_role
from src.models import UserGroupEnum
from src.schemas.payments import AdminPaymentListParams, PaymentListResponse
from src.services import payments as service

router = APIRouter(
    prefix="/admin/payments",
    tags=["admin"],
    dependencies=[Depends(require_role(UserGroupEnum.MODERATOR))],
)


@router.get("", response_model=PaymentListResponse, summary="List all payments (moderator)")
async def list_all_payments(
    params: Annotated[AdminPaymentListParams, Query()],
    db: AsyncSession = Depends(get_db),
) -> PaymentListResponse:
    """Filters: `user_id`, `status`, `created_from` / `created_to`. Newest first."""
    return await service.list_payments(
        db,
        page=params.page,
        page_size=params.page_size,
        user_id=params.user_id,
        payment_status=params.status,
        created_from=params.created_from,
        created_to=params.created_to,
    )

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import require_role
from src.models import User, UserGroupEnum
from src.schemas.cart import CartResponse
from src.services import cart as service

router = APIRouter(
    prefix="/admin/carts",
    tags=["admin"],
    dependencies=[Depends(require_role(UserGroupEnum.MODERATOR))],
)


@router.get(
    "/{user_id}",
    response_model=CartResponse,
    summary="View a user's cart (moderator)",
    responses={404: {"description": "User not found"}},
)
async def get_user_cart(user_id: int, db: AsyncSession = Depends(get_db)) -> CartResponse:
    """For analysis and troubleshooting. A user without a cart gets an empty one."""
    if await db.scalar(select(User.id).where(User.id == user_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return await service.get_cart(db, user_id)

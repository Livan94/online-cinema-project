from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.database import get_db
from src.dependencies import require_role
from src.models import User, UserGroup, UserGroupEnum
from src.schemas.auth import GroupUpdateRequest, UserDetailResponse

router = APIRouter(
    prefix="/admin/users",
    tags=["admin"],
    dependencies=[Depends(require_role(UserGroupEnum.ADMIN))],
)


async def _get_user_or_404(db: AsyncSession, user_id: int) -> User:
    user = await db.scalar(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.group), selectinload(User.activation_token))
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user


@router.patch(
    "/{user_id}/group",
    response_model=UserDetailResponse,
    summary="Change a user's group (admin only)",
    responses={404: {"description": "User not found"}},
)
async def change_group(
    user_id: int, data: GroupUpdateRequest, db: AsyncSession = Depends(get_db)
) -> UserDetailResponse:
    """Moves the user to USER, MODERATOR or ADMIN."""
    user = await _get_user_or_404(db, user_id)
    group = (await db.scalars(select(UserGroup).where(UserGroup.name == data.group))).one()
    user.group = group
    await db.commit()
    return UserDetailResponse.from_user(user)


@router.post(
    "/{user_id}/activate",
    response_model=UserDetailResponse,
    summary="Activate a user manually (admin only)",
    responses={404: {"description": "User not found"}},
)
async def activate_user(user_id: int, db: AsyncSession = Depends(get_db)) -> UserDetailResponse:
    """Activates the account without an email token and removes its pending token."""
    user = await _get_user_or_404(db, user_id)
    user.is_active = True
    if user.activation_token is not None:
        await db.delete(user.activation_token)
    await db.commit()
    return UserDetailResponse.from_user(user)

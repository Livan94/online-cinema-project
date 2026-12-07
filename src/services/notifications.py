import math

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Notification, User
from src.schemas.notifications import NotificationListParams, NotificationListResponse
from src.services.db_utils import rows_affected


async def list_notifications(
    db: AsyncSession, user: User, params: NotificationListParams
) -> NotificationListResponse:
    conditions = [Notification.user_id == user.id]
    if params.unread_only:
        conditions.append(Notification.is_read.is_(False))

    total = await db.scalar(select(func.count()).select_from(Notification).where(*conditions)) or 0
    unread_count = (
        await db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        )
        or 0
    )
    items = (
        await db.scalars(
            select(Notification)
            .where(*conditions)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(params.page_size)
            .offset((params.page - 1) * params.page_size)
        )
    ).all()

    return NotificationListResponse(
        items=list(items),
        total=total,
        unread_count=unread_count,
        page=params.page,
        page_size=params.page_size,
        pages=math.ceil(total / params.page_size),
    )


async def mark_read(db: AsyncSession, user: User, notification_id: int) -> None:
    result = await db.execute(
        update(Notification)
        .where(Notification.id == notification_id, Notification.user_id == user.id)
        .values(is_read=True)
    )
    if rows_affected(result) == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    await db.commit()


async def mark_all_read(db: AsyncSession, user: User) -> None:
    await db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    await db.commit()

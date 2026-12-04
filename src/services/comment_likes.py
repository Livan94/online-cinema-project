from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import CommentLike, Notification, NotificationType, User
from src.schemas.interactions import CommentLikeSummary
from src.services.comments import get_comment_or_404


async def like_comment(db: AsyncSession, user: User, comment_id: int) -> None:
    comment = await get_comment_or_404(db, comment_id)
    inserted = await db.execute(
        pg_insert(CommentLike)
        .values(user_id=user.id, comment_id=comment_id)
        .on_conflict_do_nothing()
        .returning(CommentLike.user_id)
    )
    is_new_like = inserted.first() is not None

    if is_new_like and comment.user_id != user.id:
        already_notified = await db.scalar(
            select(Notification.id).where(
                Notification.type == NotificationType.COMMENT_LIKE,
                Notification.actor_id == user.id,
                Notification.comment_id == comment_id,
            )
        )
        if already_notified is None:
            db.add(
                Notification(
                    user_id=comment.user_id,
                    type=NotificationType.COMMENT_LIKE,
                    actor_id=user.id,
                    movie_id=comment.movie_id,
                    comment_id=comment_id,
                )
            )
    await db.commit()


async def unlike_comment(db: AsyncSession, user: User, comment_id: int) -> None:
    await get_comment_or_404(db, comment_id)
    await db.execute(
        delete(CommentLike).where(
            CommentLike.user_id == user.id, CommentLike.comment_id == comment_id
        )
    )
    await db.commit()


async def get_like_summary(db: AsyncSession, user: User, comment_id: int) -> CommentLikeSummary:
    likes_count = await db.scalar(
        select(func.count()).select_from(CommentLike).where(CommentLike.comment_id == comment_id)
    )
    liked = await db.scalar(
        select(CommentLike.user_id).where(
            CommentLike.comment_id == comment_id, CommentLike.user_id == user.id
        )
    )
    return CommentLikeSummary(likes_count=likes_count or 0, liked_by_me=liked is not None)

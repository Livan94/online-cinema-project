from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.dependencies import GROUP_RANK
from src.models import (
    Comment,
    CommentLike,
    Movie,
    Notification,
    NotificationType,
    User,
    UserGroupEnum,
)
from src.schemas.interactions import CommentCreate, CommentResponse
from src.services.interactions import ensure_movie_exists


@dataclass
class CreatedComment:
    comment: Comment
    notified_user: User | None
    movie_name: str


async def get_comment_or_404(db: AsyncSession, comment_id: int) -> Comment:
    comment = await db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found")
    return comment


def to_response(
    comment: Comment,
    replies: list[Comment],
    likes: dict[int, int],
    liked_ids: set[int],
) -> CommentResponse:
    def build(item: Comment) -> CommentResponse:
        response = CommentResponse.model_validate(item)
        response.likes_count = likes.get(item.id, 0)
        response.liked_by_me = item.id in liked_ids
        return response

    response = build(comment)
    response.replies = [build(reply) for reply in replies]
    return response


async def create_comment(
    db: AsyncSession, movie_id: int, user: User, data: CommentCreate
) -> CreatedComment:
    movie_name = await db.scalar(select(Movie.name).where(Movie.id == movie_id))
    if movie_name is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Movie not found")

    parent = None
    if data.parent_id is not None:
        parent = await db.get(Comment, data.parent_id)
        if parent is None or parent.movie_id != movie_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Parent comment not found")
        if parent.parent_id is not None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Replies to replies are not supported; reply to the top-level comment",
            )

    comment = Comment(movie_id=movie_id, user_id=user.id, parent_id=data.parent_id, text=data.text)
    db.add(comment)

    notified_user = None
    if parent is not None and parent.user_id != user.id:
        await db.flush()
        db.add(
            Notification(
                user_id=parent.user_id,
                type=NotificationType.REPLY,
                actor_id=user.id,
                movie_id=movie_id,
                comment_id=parent.id,
                reply_id=comment.id,
            )
        )
        notified_user = await db.get(User, parent.user_id)

    await db.commit()
    return CreatedComment(comment=comment, notified_user=notified_user, movie_name=movie_name)


async def list_comments(
    db: AsyncSession, movie_id: int, page: int, page_size: int, user: User | None
) -> tuple[list[CommentResponse], int]:
    await ensure_movie_exists(db, movie_id)
    top_level = (Comment.movie_id == movie_id, Comment.parent_id.is_(None))

    total = await db.scalar(select(func.count()).select_from(Comment).where(*top_level)) or 0
    comments = list(
        (
            await db.scalars(
                select(Comment)
                .where(*top_level)
                .order_by(Comment.created_at.desc(), Comment.id.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
        ).all()
    )

    replies_by_parent: dict[int, list[Comment]] = defaultdict(list)
    if comments:
        replies = await db.scalars(
            select(Comment)
            .where(Comment.parent_id.in_([comment.id for comment in comments]))
            .order_by(Comment.created_at.asc(), Comment.id.asc())
        )
        for reply in replies:
            if reply.parent_id is not None:
                replies_by_parent[reply.parent_id].append(reply)

    all_ids = [c.id for c in comments] + [r.id for rs in replies_by_parent.values() for r in rs]
    likes: dict[int, int] = {}
    liked_ids: set[int] = set()
    if all_ids:
        rows = await db.execute(
            select(CommentLike.comment_id, func.count())
            .where(CommentLike.comment_id.in_(all_ids))
            .group_by(CommentLike.comment_id)
        )
        likes = {comment_id: count for comment_id, count in rows.all()}
        if user is not None:
            liked_ids = set(
                await db.scalars(
                    select(CommentLike.comment_id).where(
                        CommentLike.comment_id.in_(all_ids), CommentLike.user_id == user.id
                    )
                )
            )

    items = [to_response(c, replies_by_parent[c.id], likes, liked_ids) for c in comments]
    return items, total


async def delete_comment(db: AsyncSession, comment_id: int, user: User) -> None:
    comment = await get_comment_or_404(db, comment_id)

    is_owner = comment.user_id == user.id
    is_moderator = GROUP_RANK[user.group.name] >= GROUP_RANK[UserGroupEnum.MODERATOR]
    if not (is_owner or is_moderator):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")

    await db.delete(comment)
    await db.commit()

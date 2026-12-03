from collections import defaultdict

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.dependencies import GROUP_RANK
from src.models import Comment, User, UserGroupEnum
from src.schemas.interactions import CommentCreate, CommentResponse
from src.services.interactions import ensure_movie_exists


def to_response(comment: Comment, replies: list[Comment]) -> CommentResponse:
    response = CommentResponse.model_validate(comment)
    response.replies = [CommentResponse.model_validate(reply) for reply in replies]
    return response


async def create_comment(
    db: AsyncSession, movie_id: int, user: User, data: CommentCreate
) -> Comment:
    await ensure_movie_exists(db, movie_id)

    if data.parent_id is not None:
        parent = await db.get(Comment, data.parent_id)
        if parent is None or parent.movie_id != movie_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Parent comment not found")
        if parent.parent_id is not None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Replies to replies are not supported; reply to the top-level comment",
            )

    comment = Comment(
        movie_id=movie_id, user_id=user.id, parent_id=data.parent_id, text=data.text
    )
    db.add(comment)
    await db.commit()
    return comment


async def list_comments(
    db: AsyncSession, movie_id: int, page: int, page_size: int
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
            replies_by_parent[reply.parent_id].append(reply)

    return [to_response(c, replies_by_parent[c.id]) for c in comments], total


async def delete_comment(db: AsyncSession, comment_id: int, user: User) -> None:
    comment = await db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found")

    is_owner = comment.user_id == user.id
    is_moderator = GROUP_RANK[user.group.name] >= GROUP_RANK[UserGroupEnum.MODERATOR]
    if not (is_owner or is_moderator):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")

    await db.delete(comment)
    await db.commit()

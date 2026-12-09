import math
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import (
    EmailSender,
    get_current_user,
    get_email_sender,
    get_optional_user,
)
from src.models import Comment, User
from src.schemas.interactions import (
    CommentCreate,
    CommentLikeSummary,
    CommentListParams,
    CommentListResponse,
    CommentResponse,
)
from src.services import comment_likes as likes_service
from src.services import comments as service
from src.services.email import build_reply_email

router = APIRouter(tags=["comments"])


@router.get(
    "/movies/{movie_id}/comments",
    response_model=CommentListResponse,
    summary="List comments of a movie",
)
async def list_comments(
    movie_id: int,
    params: Annotated[CommentListParams, Query()],
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> CommentListResponse:
    """Public. Top-level comments, newest first, paginated. Each comment contains its
    `replies` (oldest first), `likes_count` and, for authorized callers, `liked_by_me`."""
    items, total = await service.list_comments(db, movie_id, params.page, params.page_size, user)
    return CommentListResponse(
        items=items,
        total=total,
        page=params.page,
        page_size=params.page_size,
        pages=math.ceil(total / params.page_size),
    )


@router.post(
    "/movies/{movie_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Write a comment or a reply",
    responses={
        400: {"description": "Parent is already a reply"},
        404: {"description": "Movie or parent comment not found"},
    },
)
async def create_comment(
    movie_id: int,
    data: CommentCreate,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    send_email: EmailSender = Depends(get_email_sender),
) -> Comment:
    """Creates a comment. To reply, pass `parent_id` of a top-level comment of the same
    movie. The author of the parent comment gets a notification and an email."""
    created = await service.create_comment(db, movie_id, user, data)
    if created.notified_user is not None:
        subject, body = build_reply_email(created.movie_name, created.comment.text, movie_id)
        background_tasks.add_task(send_email, created.notified_user.email, subject, body)
    return created.comment


@router.put(
    "/comments/{comment_id}/like",
    response_model=CommentLikeSummary,
    summary="Like a comment",
    responses={404: {"description": "Comment not found"}},
)
async def like_comment(
    comment_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommentLikeSummary:
    """Idempotent. The comment author gets one notification per liking user."""
    await likes_service.like_comment(db, user, comment_id)
    return await likes_service.get_like_summary(db, user, comment_id)


@router.delete(
    "/comments/{comment_id}/like",
    response_model=CommentLikeSummary,
    summary="Remove my like from a comment",
    responses={404: {"description": "Comment not found"}},
)
async def unlike_comment(
    comment_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommentLikeSummary:
    """Removes the caller's like from a comment."""
    await likes_service.unlike_comment(db, user, comment_id)
    return await likes_service.get_like_summary(db, user, comment_id)


@router.delete(
    "/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a comment",
    responses={403: {"description": "Not the author and not a moderator"}},
)
async def delete_comment(
    comment_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """The author or a moderator/admin can delete a comment. Its replies are deleted too."""
    await service.delete_comment(db, comment_id, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

import math
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import get_current_user
from src.models import Comment, User
from src.schemas.interactions import (
    CommentCreate,
    CommentListParams,
    CommentListResponse,
    CommentResponse,
)
from src.services import comments as service

router = APIRouter(tags=["comments"])


@router.get(
    "/movies/{movie_id}/comments",
    response_model=CommentListResponse,
    summary="List comments of a movie",
)
async def list_comments(
    movie_id: int,
    params: Annotated[CommentListParams, Query()],
    db: AsyncSession = Depends(get_db),
) -> CommentListResponse:
    """Public. Top-level comments, newest first, paginated. Each comment contains
    its `replies` (oldest first)."""
    items, total = await service.list_comments(db, movie_id, params.page, params.page_size)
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
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Comment:
    """Creates a comment. To reply, pass `parent_id` of a top-level comment of the same movie."""
    return await service.create_comment(db, movie_id, user, data)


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

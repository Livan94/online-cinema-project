from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import get_current_user
from src.models import User
from src.schemas.catalog import MovieListParams, MovieListResponse
from src.services import catalog
from src.services import favorites as service

router = APIRouter(prefix="/favorites", tags=["favorites"])


@router.get("", response_model=MovieListResponse, summary="List my favorite movies")
async def list_favorites(
    params: Annotated[MovieListParams, Query()],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MovieListResponse:
    """Returns only the caller's favorites. Supports the same pagination, filters,
    search and sorting as `GET /movies`."""
    movies, total = await service.list_favorites(db, user, params)
    return catalog.build_list_response(movies, total, params)


@router.put(
    "/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Add a movie to favorites",
    responses={404: {"description": "Movie not found"}},
)
async def add_favorite(
    movie_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Idempotent: adding a movie that is already a favorite changes nothing."""
    await service.add_favorite(db, user, movie_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a movie from favorites",
    responses={404: {"description": "Movie not found"}},
)
async def remove_favorite(
    movie_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Idempotent: removing a movie that is not a favorite is not an error."""
    await service.remove_favorite(db, user, movie_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

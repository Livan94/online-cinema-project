from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import get_current_user
from src.models import User
from src.schemas.catalog import MovieListParams, MovieListResponse
from src.services import catalog
from src.services import orders as service

router = APIRouter(prefix="/purchases", tags=["orders"])


@router.get("", response_model=MovieListResponse, summary="List my purchased movies")
async def list_purchases(
    params: Annotated[MovieListParams, Query()],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MovieListResponse:
    """Movies from paid orders."""
    movies, total = await service.list_purchased_movies(db, user, params)
    return catalog.build_list_response(movies, total, params)

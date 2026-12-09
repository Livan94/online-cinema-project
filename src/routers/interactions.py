from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import get_current_user, get_optional_user
from src.models import User
from src.schemas.interactions import (
    RatingRequest,
    RatingSummary,
    ReactionRequest,
    ReactionSummary,
)
from src.services import interactions as service

router = APIRouter(prefix="/movies/{movie_id}", tags=["reactions and ratings"])


@router.get("/reaction", response_model=ReactionSummary, summary="Get like/dislike totals")
async def get_reaction(
    movie_id: int,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> ReactionSummary:
    """Public. If a Bearer token is sent, `my_reaction` shows the caller's reaction."""
    return await service.get_reaction_summary(db, movie_id, user)


@router.put("/reaction", response_model=ReactionSummary, summary="Like or dislike a movie")
async def set_reaction(
    movie_id: int,
    data: ReactionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReactionSummary:
    """Sets the caller's reaction (`like` or `dislike`). A new value replaces the previous one."""
    await service.set_reaction(db, movie_id, user, data.reaction)
    return await service.get_reaction_summary(db, movie_id, user)


@router.delete("/reaction", response_model=ReactionSummary, summary="Remove my reaction")
async def remove_reaction(
    movie_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReactionSummary:
    """Deletes the caller's like or dislike. Idempotent."""
    await service.remove_reaction(db, movie_id, user)
    return await service.get_reaction_summary(db, movie_id, user)


@router.get("/rating", response_model=RatingSummary, summary="Get the average user rating")
async def get_rating(
    movie_id: int,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> RatingSummary:
    """Public. Average of user ratings (1-10) and their count;
    `my_score` for an authorized caller."""
    return await service.get_rating_summary(db, movie_id, user)


@router.put("/rating", response_model=RatingSummary, summary="Rate a movie from 1 to 10")
async def set_rating(
    movie_id: int,
    data: RatingRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RatingSummary:
    """Sets or changes the caller's rating. One rating per user and movie."""
    await service.set_rating(db, movie_id, user, data.score)
    return await service.get_rating_summary(db, movie_id, user)


@router.delete("/rating", response_model=RatingSummary, summary="Remove my rating")
async def remove_rating(
    movie_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RatingSummary:
    """Deletes the caller's rating. Idempotent."""
    await service.remove_rating(db, movie_id, user)
    return await service.get_rating_summary(db, movie_id, user)

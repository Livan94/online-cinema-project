from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.schemas.catalog import GenreWithCount
from src.services import catalog as catalog_service

router = APIRouter(prefix="/genres", tags=["genres"])


@router.get(
    "/with-counts",
    response_model=list[GenreWithCount],
    summary="List genres with movie counts",
)
async def list_genres_with_counts(db: AsyncSession = Depends(get_db)) -> list[GenreWithCount]:
    """Public endpoint: every genre sorted by name with the number of movies in it
    (`0` for empty genres). To show the movies of a genre, call
    `GET /api/v1/movies?genre_id={id}`."""
    return await catalog_service.list_genres_with_counts(db)

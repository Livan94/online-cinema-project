from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import require_role
from src.models import Movie, UserGroupEnum
from src.schemas.catalog import MovieListParams, MovieListResponse
from src.schemas.movies import MovieCreate, MovieResponse, MovieUpdate
from src.services import catalog as catalog_service
from src.services import movies as movie_service

router = APIRouter(prefix="/movies", tags=["movies"])
moderator_only = [Depends(require_role(UserGroupEnum.MODERATOR))]


@router.post(
    "",
    response_model=MovieResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=moderator_only,
    summary="Create a movie (moderator)",
    responses={
        400: {"description": "Unknown certification, genre, director or star id"},
        409: {"description": "Movie with the same name, year and duration exists"},
    },
)
async def create_movie(data: MovieCreate, db: AsyncSession = Depends(get_db)) -> Movie:
    """Creates a movie and links it to existing certification, genres,
    directors and stars by their ids. `price` is a decimal with 2 places."""
    return await movie_service.create_movie(db, data)


@router.get(
    "",
    response_model=MovieListResponse,
    summary="Browse the movie catalog",
)
async def list_movies(
    params: Annotated[MovieListParams, Query()],
    db: AsyncSession = Depends(get_db),
) -> MovieListResponse:
    """Public paginated catalog.

    - **Pagination:** `page` (from 1), `page_size` (1-100, default 20).
    - **Filters:** `year`, `year_from`/`year_to`, `imdb_min`/`imdb_max`,
      `price_min`/`price_max`, `genre_id`, `director_id`, `star_id`, `certification_id`.
    - **Search:** `q` matches title, description, actor and director names (case-insensitive).
    - **Sorting:** `sort_by` = id, name, year, imdb, price, votes (popularity);
      `order` = asc or desc.
    """
    movies, total = await catalog_service.list_movies(db, params)
    return catalog_service.build_list_response(movies, total, params)


@router.get(
    "/{movie_id}",
    response_model=MovieResponse,
    summary="Get movie details",
    responses={404: {"description": "Movie not found"}},
)
async def get_movie(movie_id: int, db: AsyncSession = Depends(get_db)) -> Movie:
    """Public endpoint: returns the movie with its certification, genres,
    directors and stars."""
    return await movie_service.get_movie_or_404(db, movie_id)


@router.patch(
    "/{movie_id}",
    response_model=MovieResponse,
    dependencies=moderator_only,
    summary="Update a movie (moderator)",
    responses={404: {"description": "Movie not found"}},
)
async def update_movie(
    movie_id: int, data: MovieUpdate, db: AsyncSession = Depends(get_db)
) -> Movie:
    """Partial update: only sent fields change. Sending `genre_ids`,
    `director_ids` or `star_ids` replaces the whole list (`[]` clears it)."""
    movie = await movie_service.get_movie_or_404(db, movie_id)
    return await movie_service.update_movie(db, movie, data)


@router.delete(
    "/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=moderator_only,
    summary="Delete a movie (moderator)",
    responses={
        404: {"description": "Movie not found"},
        409: {"description": "Movie is purchased, or in user carts (repeat with force=true)"},
    },
)
async def delete_movie(
    movie_id: int,
    force: bool = Query(
        default=False, description="Delete even if the movie is in users' carts"
    ),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """If users have the movie in their carts, the first call returns 409 with the number
    of carts. Repeat with `force=true` to delete anyway; cart items are removed with it."""
    movie = await movie_service.get_movie_or_404(db, movie_id)
    await movie_service.delete_movie(db, movie, force)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

import math
from collections.abc import Sequence

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from src.models import Director, Genre, Movie, Star
from src.models.movies import movie_genres
from src.schemas.catalog import (
    GenreWithCount,
    MovieListParams,
    MovieListResponse,
    MovieSortField,
    SortOrder,
)

SORT_COLUMNS = {
    MovieSortField.ID: Movie.id,
    MovieSortField.NAME: Movie.name,
    MovieSortField.YEAR: Movie.year,
    MovieSortField.IMDB: Movie.imdb,
    MovieSortField.PRICE: Movie.price,
    MovieSortField.VOTES: Movie.votes,
}


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_conditions(params: MovieListParams) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []

    if params.q:
        pattern = f"%{escape_like(params.q)}%"
        conditions.append(
            or_(
                Movie.name.ilike(pattern, escape="\\"),
                Movie.description.ilike(pattern, escape="\\"),
                Movie.stars.any(Star.name.ilike(pattern, escape="\\")),
                Movie.directors.any(Director.name.ilike(pattern, escape="\\")),
            )
        )

    if params.year is not None:
        conditions.append(Movie.year == params.year)
    if params.year_from is not None:
        conditions.append(Movie.year >= params.year_from)
    if params.year_to is not None:
        conditions.append(Movie.year <= params.year_to)
    if params.imdb_min is not None:
        conditions.append(Movie.imdb >= params.imdb_min)
    if params.imdb_max is not None:
        conditions.append(Movie.imdb <= params.imdb_max)
    if params.price_min is not None:
        conditions.append(Movie.price >= params.price_min)
    if params.price_max is not None:
        conditions.append(Movie.price <= params.price_max)
    if params.certification_id is not None:
        conditions.append(Movie.certification_id == params.certification_id)
    if params.genre_id is not None:
        conditions.append(Movie.genres.any(Genre.id == params.genre_id))
    if params.director_id is not None:
        conditions.append(Movie.directors.any(Director.id == params.director_id))
    if params.star_id is not None:
        conditions.append(Movie.stars.any(Star.id == params.star_id))

    return conditions


async def list_movies(
    db: AsyncSession,
    params: MovieListParams,
    extra_conditions: Sequence[ColumnElement[bool]] = (),
) -> tuple[list[Movie], int]:
    conditions = [*build_conditions(params), *extra_conditions]

    total = await db.scalar(select(func.count()).select_from(Movie).where(*conditions)) or 0

    column = SORT_COLUMNS[params.sort_by]
    ordering = column.desc() if params.order is SortOrder.DESC else column.asc()

    statement = (
        select(Movie)
        .where(*conditions)
        .order_by(ordering, Movie.id.asc())
        .options(lazyload(Movie.directors), lazyload(Movie.stars))
        .limit(params.page_size)
        .offset((params.page - 1) * params.page_size)
    )
    movies = list((await db.scalars(statement)).all())
    return movies, total


def build_list_response(
    movies: list[Movie], total: int, params: MovieListParams
) -> MovieListResponse:
    return MovieListResponse(
        items=movies,
        total=total,
        page=params.page,
        page_size=params.page_size,
        pages=math.ceil(total / params.page_size),
    )


async def list_genres_with_counts(db: AsyncSession) -> list[GenreWithCount]:
    statement = (
        select(Genre.id, Genre.name, func.count(movie_genres.c.movie_id).label("movies_count"))
        .select_from(Genre)
        .outerjoin(movie_genres, movie_genres.c.genre_id == Genre.id)
        .group_by(Genre.id, Genre.name)
        .order_by(Genre.name)
    )
    rows = (await db.execute(statement)).all()
    return [GenreWithCount.model_validate(row, from_attributes=True) for row in rows]

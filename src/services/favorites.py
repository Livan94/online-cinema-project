from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Favorite, Movie, User
from src.schemas.catalog import MovieListParams
from src.services import catalog
from src.services.interactions import ensure_movie_exists


async def add_favorite(db: AsyncSession, user: User, movie_id: int) -> None:
    await ensure_movie_exists(db, movie_id)
    await db.execute(
        pg_insert(Favorite)
        .values(user_id=user.id, movie_id=movie_id)
        .on_conflict_do_nothing()
    )
    await db.commit()


async def remove_favorite(db: AsyncSession, user: User, movie_id: int) -> None:
    await ensure_movie_exists(db, movie_id)
    await db.execute(
        delete(Favorite).where(Favorite.user_id == user.id, Favorite.movie_id == movie_id)
    )
    await db.commit()


async def list_favorites(
    db: AsyncSession, user: User, params: MovieListParams
) -> tuple[list[Movie], int]:
    favorite_ids = select(Favorite.movie_id).where(Favorite.user_id == user.id)
    return await catalog.list_movies(db, params, extra_conditions=[Movie.id.in_(favorite_ids)])

from fastapi import HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import (
    Certification,
    Director,
    Genre,
    Movie,
    Star,
    CartItem,
    Order,
    OrderItem,
    OrderStatus,
)
from src.schemas.movies import MovieCreate, MovieUpdate
from src.services.db_utils import commit_or_conflict

MOVIE_CONFLICT = "Movie with this name, year and duration already exists"


async def fetch_by_ids(db: AsyncSession, model, ids: list[int], label: str) -> list:
    unique_ids = set(ids)
    if not unique_ids:
        return []
    items = list((await db.scalars(select(model).where(model.id.in_(unique_ids)))).all())
    missing = unique_ids - {item.id for item in items}
    if missing:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown {label} ids: {sorted(missing)}")
    return items


async def get_certification(db: AsyncSession, certification_id: int) -> Certification:
    certification = await db.get(Certification, certification_id)
    if certification is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Unknown certification id: {certification_id}"
        )
    return certification


async def get_movie_or_404(db: AsyncSession, movie_id: int) -> Movie:
    movie = await db.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Movie not found")
    return movie


async def create_movie(db: AsyncSession, data: MovieCreate) -> Movie:
    movie = Movie(
        **data.model_dump(exclude={"certification_id", "genre_ids", "director_ids", "star_ids"}),
        certification=await get_certification(db, data.certification_id),
        genres=await fetch_by_ids(db, Genre, data.genre_ids, "genre"),
        directors=await fetch_by_ids(db, Director, data.director_ids, "director"),
        stars=await fetch_by_ids(db, Star, data.star_ids, "star"),
    )
    db.add(movie)
    await commit_or_conflict(db, MOVIE_CONFLICT)
    return movie


async def update_movie(db: AsyncSession, movie: Movie, data: MovieUpdate) -> Movie:
    changes = data.model_dump(exclude_unset=True)

    if (certification_id := changes.pop("certification_id", None)) is not None:
        movie.certification = await get_certification(db, certification_id)
    if (ids := changes.pop("genre_ids", None)) is not None:
        movie.genres = await fetch_by_ids(db, Genre, ids, "genre")
    if (ids := changes.pop("director_ids", None)) is not None:
        movie.directors = await fetch_by_ids(db, Director, ids, "director")
    if (ids := changes.pop("star_ids", None)) is not None:
        movie.stars = await fetch_by_ids(db, Star, ids, "star")

    for field, value in changes.items():
        setattr(movie, field, value)

    await commit_or_conflict(db, MOVIE_CONFLICT)
    return movie


async def delete_movie(db: AsyncSession, movie: Movie, force: bool = False) -> None:
    purchases_count = await db.scalar(
        select(func.count())
        .select_from(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .where(OrderItem.movie_id == movie.id, Order.status == OrderStatus.PAID)
    )
    if purchases_count:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Movie has been purchased {purchases_count} time(s) and cannot be deleted",
        )
    if not force:
        carts_count = await db.scalar(
            select(func.count()).select_from(CartItem).where(CartItem.movie_id == movie.id)
        )
        if carts_count:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Movie is in {carts_count} user cart(s). "
                "Repeat the request with force=true to delete it anyway",
            )
    await db.delete(movie)
    await db.commit()

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from src.models import Cart, CartItem, Movie
from src.schemas.cart import CartItemResponse, CartResponse
from src.schemas.movies import NamedResponse
from src.services.db_utils import commit_or_conflict, rows_affected
from src.services.interactions import ensure_movie_exists
from src.services.orders import has_purchased


def _cart_id_of(user_id: int):
    return select(Cart.id).where(Cart.user_id == user_id).scalar_subquery()


async def get_cart(db: AsyncSession, user_id: int) -> CartResponse:
    rows = (
        await db.execute(
            select(CartItem.added_at, Movie)
            .select_from(CartItem)
            .join(Cart, Cart.id == CartItem.cart_id)
            .join(Movie, Movie.id == CartItem.movie_id)
            .where(Cart.user_id == user_id)
            .order_by(CartItem.added_at, CartItem.id)
            .options(lazyload(Movie.directors), lazyload(Movie.stars))
        )
    ).all()

    items = [
        CartItemResponse(
            movie_id=movie.id,
            name=movie.name,
            year=movie.year,
            price=movie.price,
            genres=[NamedResponse.model_validate(genre) for genre in movie.genres],
            added_at=added_at,
        )
        for added_at, movie in rows
    ]
    total = sum((item.price for item in items), Decimal("0.00"))
    return CartResponse(items=items, items_count=len(items), total_price=total)


async def add_item(db: AsyncSession, user_id: int, movie_id: int) -> None:
    await ensure_movie_exists(db, movie_id)
    if await has_purchased(db, user_id, movie_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already purchased this movie")
    await db.execute(
        pg_insert(Cart).values(user_id=user_id).on_conflict_do_nothing(index_elements=["user_id"])
    )
    cart_id = await db.scalar(select(Cart.id).where(Cart.user_id == user_id))
    db.add(CartItem(cart_id=cart_id, movie_id=movie_id))
    await commit_or_conflict(db, "Movie is already in the cart")


async def remove_item(db: AsyncSession, user_id: int, movie_id: int) -> None:
    result = await db.execute(
        delete(CartItem).where(
            CartItem.cart_id == _cart_id_of(user_id), CartItem.movie_id == movie_id
        )
    )
    if rows_affected(result) == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Movie is not in the cart")
    await db.commit()


async def clear_cart(db: AsyncSession, user_id: int) -> None:
    await db.execute(delete(CartItem).where(CartItem.cart_id == _cart_id_of(user_id)))
    await db.commit()


async def remove_movies_from_cart(db: AsyncSession, user_id: int, movie_ids: list[int]) -> None:
    await db.execute(
        delete(CartItem).where(
            CartItem.cart_id == _cart_id_of(user_id), CartItem.movie_id.in_(movie_ids)
        )
    )

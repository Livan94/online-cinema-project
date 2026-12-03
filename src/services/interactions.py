from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Movie, MovieRating, MovieReaction, User
from src.models.interactions import utcnow
from src.schemas.interactions import RatingSummary, ReactionSummary, ReactionType


async def ensure_movie_exists(db: AsyncSession, movie_id: int) -> None:
    if await db.scalar(select(Movie.id).where(Movie.id == movie_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Movie not found")


async def get_reaction_summary(
    db: AsyncSession, movie_id: int, user: User | None
) -> ReactionSummary:
    await ensure_movie_exists(db, movie_id)
    likes, dislikes = (
        await db.execute(
            select(
                func.count().filter(MovieReaction.is_like.is_(True)),
                func.count().filter(MovieReaction.is_like.is_(False)),
            ).where(MovieReaction.movie_id == movie_id)
        )
    ).one()

    my_reaction = None
    if user is not None:
        is_like = await db.scalar(
            select(MovieReaction.is_like).where(
                MovieReaction.movie_id == movie_id, MovieReaction.user_id == user.id
            )
        )
        if is_like is not None:
            my_reaction = ReactionType.LIKE if is_like else ReactionType.DISLIKE
    return ReactionSummary(likes=likes, dislikes=dislikes, my_reaction=my_reaction)


async def set_reaction(
    db: AsyncSession, movie_id: int, user: User, reaction: ReactionType
) -> None:
    await ensure_movie_exists(db, movie_id)
    is_like = reaction is ReactionType.LIKE
    statement = (
        pg_insert(MovieReaction)
        .values(user_id=user.id, movie_id=movie_id, is_like=is_like)
        .on_conflict_do_update(
            index_elements=["user_id", "movie_id"], set_={"is_like": is_like}
        )
    )
    await db.execute(statement)
    await db.commit()


async def remove_reaction(db: AsyncSession, movie_id: int, user: User) -> None:
    await ensure_movie_exists(db, movie_id)
    await db.execute(
        delete(MovieReaction).where(
            MovieReaction.movie_id == movie_id, MovieReaction.user_id == user.id
        )
    )
    await db.commit()


async def get_rating_summary(db: AsyncSession, movie_id: int, user: User | None) -> RatingSummary:
    await ensure_movie_exists(db, movie_id)
    average, count = (
        await db.execute(
            select(func.avg(MovieRating.score), func.count()).where(
                MovieRating.movie_id == movie_id
            )
        )
    ).one()

    my_score = None
    if user is not None:
        my_score = await db.scalar(
            select(MovieRating.score).where(
                MovieRating.movie_id == movie_id, MovieRating.user_id == user.id
            )
        )
    return RatingSummary(
        average=round(float(average), 2) if average is not None else None,
        count=count,
        my_score=my_score,
    )


async def set_rating(db: AsyncSession, movie_id: int, user: User, score: int) -> None:
    await ensure_movie_exists(db, movie_id)
    statement = (
        pg_insert(MovieRating)
        .values(user_id=user.id, movie_id=movie_id, score=score)
        .on_conflict_do_update(
            index_elements=["user_id", "movie_id"],
            set_={"score": score, "updated_at": utcnow()},
        )
    )
    await db.execute(statement)
    await db.commit()


async def remove_rating(db: AsyncSession, movie_id: int, user: User) -> None:
    await ensure_movie_exists(db, movie_id)
    await db.execute(
        delete(MovieRating).where(
            MovieRating.movie_id == movie_id, MovieRating.user_id == user.id
        )
    )
    await db.commit()

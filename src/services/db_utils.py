from typing import Any, cast

from fastapi import HTTPException, status
from sqlalchemy.engine import CursorResult, Result
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


async def commit_or_conflict(db: AsyncSession, detail: str) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail)


def rows_affected(result: Result[Any]) -> int:
    """Number of rows matched by an UPDATE or DELETE statement."""
    return cast("CursorResult[Any]", result).rowcount

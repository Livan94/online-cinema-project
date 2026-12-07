from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import require_role
from src.models import Certification, Director, Genre, Star, UserGroupEnum
from src.schemas.movies import NamedPayload, NamedResponse
from src.services.db_utils import commit_or_conflict

ReferenceModel = type[Genre] | type[Star] | type[Director] | type[Certification]


def create_reference_router(
    model: ReferenceModel, *, prefix: str, tag: str, label: str
) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    moderator_only = [Depends(require_role(UserGroupEnum.MODERATOR))]
    exists_detail = f"A {label} with this name already exists"

    async def get_or_404(db: AsyncSession, item_id: int):
        item = await db.get(model, item_id)
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label.capitalize()} not found")
        return item

    @router.get("", response_model=list[NamedResponse], summary=f"List {label}s")
    async def list_items(db: AsyncSession = Depends(get_db)):
        """Public endpoint: all items sorted by name."""
        return (await db.scalars(select(model).order_by(model.name))).all()

    @router.post(
        "",
        response_model=NamedResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=moderator_only,
        summary=f"Create a {label} (moderator)",
        description=f"Adds a {label}; names must be unique.",
        responses={409: {"description": "Name already exists"}},
    )
    async def create_item(data: NamedPayload, db: AsyncSession = Depends(get_db)):
        item = model(name=data.name)
        db.add(item)
        await commit_or_conflict(db, exists_detail)
        return item

    @router.put(
        "/{item_id}",
        response_model=NamedResponse,
        dependencies=moderator_only,
        summary=f"Rename a {label} (moderator)",
        description=f"Changes the name of a {label}.",
        responses={404: {"description": "Not found"}, 409: {"description": "Name already exists"}},
    )
    async def update_item(item_id: int, data: NamedPayload, db: AsyncSession = Depends(get_db)):
        item = await get_or_404(db, item_id)
        item.name = data.name
        await commit_or_conflict(db, exists_detail)
        return item

    @router.delete(
        "/{item_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=moderator_only,
        summary=f"Delete a {label} (moderator)",
        description=f"Deletes a {label} that no movie uses.",
        responses={
            404: {"description": "Not found"},
            409: {"description": "Item is in use and cannot be deleted"},
        },
    )
    async def delete_item(item_id: int, db: AsyncSession = Depends(get_db)) -> Response:
        item = await get_or_404(db, item_id)
        try:
            await db.delete(item)
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"This {label} is in use and cannot be deleted"
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router


genres_router = create_reference_router(Genre, prefix="/genres", tag="genres", label="genre")
stars_router = create_reference_router(Star, prefix="/stars", tag="stars", label="star")
directors_router = create_reference_router(
    Director, prefix="/directors", tag="directors", label="director"
)
certifications_router = create_reference_router(
    Certification, prefix="/certifications", tag="certifications", label="certification"
)

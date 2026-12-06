from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import get_current_user
from src.models import User
from src.schemas.cart import AddToCartRequest, CartResponse
from src.services import cart as service

router = APIRouter(prefix="/cart", tags=["cart"])


@router.get("", response_model=CartResponse, summary="View my cart")
async def get_cart(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> CartResponse:
    """Movies in the cart (title, price, genres, release year) with the total price."""
    return await service.get_cart(db, user.id)


@router.post(
    "/items",
    response_model=CartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a movie to the cart",
    responses={
        404: {"description": "Movie not found"},
        409: {"description": "Already in the cart or already purchased"},
    },
)
async def add_item(
    data: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    """Adds a movie and returns the updated cart. Each movie can be added only once."""
    await service.add_item(db, user.id, data.movie_id)
    return await service.get_cart(db, user.id)


@router.delete(
    "/items/{movie_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a movie from the cart",
    responses={404: {"description": "Movie is not in the cart"}},
)
async def remove_item(
    movie_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Removes one movie from the cart."""
    await service.remove_item(db, user.id, movie_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, summary="Clear my cart")
async def clear_cart(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> Response:
    """Removes all movies from the cart. Idempotent."""
    await service.clear_cart(db, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

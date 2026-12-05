from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.routers.accounts import router as accounts_router
from src.routers.admin import router as admin_router
from src.routers.auth import router as auth_router
from src.routers.movies import router as movies_router
from src.routers.reference import (
    certifications_router,
    directors_router,
    genres_router,
    stars_router,
)
from src.routers.genres import router as genres_counts_router
from src.routers.comments import router as comments_router
from src.routers.interactions import router as interactions_router
from src.routers.favorites import router as favorites_router
from src.routers.notifications import router as notifications_router
from src.routers.admin_cart import router as admin_cart_router
from src.routers.cart import router as cart_router
from src.routers.orders import router as orders_router
from src.routers.purchases import router as purchases_router
from src.routers.admin_orders import router as admin_orders_router
from src.routers.payments import router as payments_router


app = FastAPI(title="Online Cinema API", version="0.1.0")
app.include_router(accounts_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/v1")
app.include_router(movies_router, prefix="/api/v1")
app.include_router(genres_router, prefix="/api/v1")
app.include_router(stars_router, prefix="/api/v1")
app.include_router(directors_router, prefix="/api/v1")
app.include_router(certifications_router, prefix="/api/v1")
app.include_router(genres_counts_router, prefix="/api/v1")
app.include_router(interactions_router, prefix="/api/v1")
app.include_router(comments_router, prefix="/api/v1")
app.include_router(favorites_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(cart_router, prefix="/api/v1")
app.include_router(admin_cart_router, prefix="/api/v1")
app.include_router(orders_router, prefix="/api/v1")
app.include_router(purchases_router, prefix="/api/v1")
app.include_router(admin_orders_router, prefix="/api/v1")
app.include_router(payments_router, prefix="/api/v1")


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db", tags=["system"])
async def health_check_db(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    await db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}

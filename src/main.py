import tomllib
from pathlib import Path

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.openapi import API_DESCRIPTION, OPENAPI_TAGS, build_openapi
from src.routers.accounts import router as accounts_router
from src.routers.admin import router as admin_router
from src.routers.admin_cart import router as admin_cart_router
from src.routers.admin_orders import router as admin_orders_router
from src.routers.admin_payments import router as admin_payments_router
from src.routers.auth import router as auth_router
from src.routers.cart import router as cart_router
from src.routers.comments import router as comments_router
from src.routers.docs import router as docs_router
from src.routers.favorites import router as favorites_router
from src.routers.genres import router as genres_counts_router
from src.routers.interactions import router as interactions_router
from src.routers.movies import router as movies_router
from src.routers.notifications import router as notifications_router
from src.routers.orders import router as orders_router
from src.routers.payments import router as payments_router
from src.routers.purchases import router as purchases_router
from src.routers.reference import (
    certifications_router,
    directors_router,
    genres_router,
    stars_router,
)

API_V1_PREFIX = "/api/v1"

PYPROJECT_PATH = Path(__file__).resolve().parent.parent / "pyproject.toml"


def get_project_version() -> str:
    with PYPROJECT_PATH.open("rb") as file:
        return str(tomllib.load(file)["project"]["version"])


ROUTERS = (
    accounts_router,
    auth_router,
    admin_router,
    movies_router,
    genres_router,
    stars_router,
    directors_router,
    certifications_router,
    genres_counts_router,
    interactions_router,
    comments_router,
    favorites_router,
    notifications_router,
    cart_router,
    admin_cart_router,
    orders_router,
    purchases_router,
    admin_orders_router,
    payments_router,
    admin_payments_router,
)

app = FastAPI(
    title="Online Cinema API",
    version=get_project_version(),
    description=API_DESCRIPTION,
    openapi_tags=OPENAPI_TAGS,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

for router in ROUTERS:
    app.include_router(router, prefix=API_V1_PREFIX)

app.include_router(docs_router)
app.openapi = lambda: build_openapi(app)  # type: ignore[method-assign]


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Liveness check."""
    return {"status": "ok"}


@app.get("/health/db", tags=["system"])
async def health_check_db(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """Checks the database connection."""
    await db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}

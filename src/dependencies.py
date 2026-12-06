from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBasic,
    HTTPBasicCredentials,
    HTTPBearer,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.database import get_db
from src.models import User, UserGroupEnum
from src.security.jwt import InvalidTokenError, decode_token
from src.security.passwords import verify_password
from src.services.email import EmailSender
from src.tasks.email import queue_email
from src.config import settings
from src.services.payment_gateway import PaymentGateway, StripeGateway


bearer_scheme = HTTPBearer()
basic_scheme = HTTPBasic(auto_error=False)
optional_bearer_scheme = HTTPBearer(auto_error=False)

GROUP_RANK = {
    UserGroupEnum.USER: 1,
    UserGroupEnum.MODERATOR: 2,
    UserGroupEnum.ADMIN: 3,
}


def get_email_sender() -> EmailSender:
    return queue_email


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = decode_token(credentials.credentials, "access")
    except InvalidTokenError:
        raise unauthorized

    user = await db.scalar(
        select(User).where(User.id == user_id).options(selectinload(User.group))
    )
    if user is None or not user.is_active:
        raise unauthorized
    return user


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    if credentials is None:
        return None
    return await get_current_user(credentials, db)


class RequireRole:
    def __init__(self, minimum: UserGroupEnum) -> None:
        self.minimum = minimum

    async def __call__(self, user: User = Depends(get_current_user)) -> User:
        if GROUP_RANK[user.group.name] < GROUP_RANK[self.minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
        return user


def require_role(minimum: UserGroupEnum) -> RequireRole:
    return RequireRole(minimum)


def get_payment_gateway() -> PaymentGateway:
    if not settings.STRIPE_SECRET_KEY:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Payments are not configured")
    return StripeGateway(
        settings.STRIPE_SECRET_KEY,
        settings.STRIPE_CURRENCY,
        settings.APP_BASE_URL,
        settings.STRIPE_WEBHOOK_SECRET,
    )


async def get_docs_user(
    bearer: HTTPAuthorizationCredentials | None = Depends(optional_bearer_scheme),
    basic: HTTPBasicCredentials | None = Depends(basic_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if bearer is not None:
        return await get_current_user(bearer, db)
    if basic is not None:
        user = await db.scalar(select(User).where(User.email == basic.username))
        if (
            user is not None
            and user.is_active
            and verify_password(basic.password, user.hashed_password)
        ):
            return user
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Authentication required",
        headers={"WWW-Authenticate": 'Basic realm="API docs"'},
    )

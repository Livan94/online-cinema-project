from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.database import get_db
from src.dependencies import get_email_sender
from src.models import ActivationToken, User, UserGroup, UserGroupEnum
from src.models.accounts import expires_in
from src.schemas.accounts import (
    ActivateRequest,
    MessageResponse,
    ResendActivationRequest,
    UserRegisterRequest,
    UserResponse,
)
from src.security.passwords import hash_password
from src.services.email import EmailSender, build_activation_email
from src.services.tokens import generate_token

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    responses={409: {"description": "Email is already registered"}},
)
async def register(
    data: UserRegisterRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    send_email: EmailSender = Depends(get_email_sender),
) -> User:
    """Create an inactive account in the USER group and email an activation
    token that is valid for 24 hours. Password must be 8-128 characters and
    contain lowercase, uppercase, a digit and a special character."""
    if await db.scalar(select(User.id).where(User.email == data.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "User with this email already exists")

    group = await db.scalar(select(UserGroup).where(UserGroup.name == UserGroupEnum.USER))
    if group is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Default group is missing")

    token = generate_token()
    user = User(
        email=data.email,
        hashed_password=hash_password(data.password),
        group_id=group.id,
        activation_token=ActivationToken(token=token),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "User with this email already exists")

    subject, body = build_activation_email(token)
    background_tasks.add_task(send_email, user.email, subject, body)
    return user


@router.post(
    "/activate",
    response_model=MessageResponse,
    summary="Activate an account",
    responses={400: {"description": "Token is invalid or expired"}},
)
async def activate(data: ActivateRequest, db: AsyncSession = Depends(get_db)) -> MessageResponse:
    """Activate the account that owns the token. The token is single-use."""
    activation = await db.scalar(
        select(ActivationToken)
        .where(ActivationToken.token == data.token)
        .options(selectinload(ActivationToken.user))
    )
    if activation is None or activation.expires_at < datetime.now(UTC):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired activation token")

    activation.user.is_active = True
    await db.delete(activation)
    await db.commit()
    return MessageResponse(message="Account activated successfully")


@router.post(
    "/activation/resend",
    response_model=MessageResponse,
    summary="Resend the activation token",
)
async def resend_activation(
    data: ResendActivationRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    send_email: EmailSender = Depends(get_email_sender),
) -> MessageResponse:
    """Issue a new 24-hour token for an inactive account. The response is the
    same for unknown and already active emails, so accounts cannot be probed."""
    user = await db.scalar(
        select(User).where(User.email == data.email).options(selectinload(User.activation_token))
    )
    if user is not None and not user.is_active:
        token = generate_token()
        if user.activation_token is None:
            user.activation_token = ActivationToken(token=token)
        else:
            user.activation_token.token = token
            user.activation_token.expires_at = expires_in(hours=24)()
        await db.commit()

        subject, body = build_activation_email(token)
        background_tasks.add_task(send_email, user.email, subject, body)

    return MessageResponse(
        message="If the account exists and is inactive, a new token has been sent"
    )

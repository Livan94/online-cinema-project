from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.database import get_db
from src.dependencies import get_current_user, get_email_sender
from src.models import PasswordResetToken, RefreshToken, User
from src.models.accounts import expires_in
from src.schemas.accounts import MessageResponse
from src.schemas.auth import (
    AccessTokenResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RefreshRequest,
    ResetPasswordRequest,
    TokenPairResponse,
    UserDetailResponse,
)
from src.security.jwt import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    refresh_token_expiry,
)
from src.security.passwords import hash_password, verify_password
from src.services.email import EmailSender, build_password_reset_email
from src.services.tokens import generate_token

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=TokenPairResponse,
    summary="Log in and get a JWT pair",
    responses={
        401: {"description": "Invalid email or password"},
        403: {"description": "Account is not activated"},
    },
)
async def login(data: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenPairResponse:
    """Returns a short-lived access token (15 min) and a refresh token (7 days)."""
    user = await db.scalar(select(User).where(User.email == data.email))
    if user is None or not verify_password(data.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is not activated")

    refresh_token = create_refresh_token(user.id)
    db.add(RefreshToken(user_id=user.id, token=refresh_token, expires_at=refresh_token_expiry()))
    await db.commit()
    return TokenPairResponse(
        access_token=create_access_token(user.id), refresh_token=refresh_token
    )


@router.post(
    "/refresh",
    response_model=AccessTokenResponse,
    summary="Get a new access token",
    responses={401: {"description": "Refresh token is invalid, expired or revoked"}},
)
async def refresh(data: RefreshRequest, db: AsyncSession = Depends(get_db)) -> AccessTokenResponse:
    """Exchange a valid refresh token for a new access token."""
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    try:
        decode_token(data.refresh_token, "refresh")
    except InvalidTokenError:
        raise unauthorized

    stored = await db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token == data.refresh_token)
        .options(selectinload(RefreshToken.user))
    )
    if stored is None or stored.expires_at < datetime.now(UTC) or not stored.user.is_active:
        raise unauthorized
    return AccessTokenResponse(access_token=create_access_token(stored.user_id))


@router.post("/logout", response_model=MessageResponse, summary="Revoke a refresh token")
async def logout(data: RefreshRequest, db: AsyncSession = Depends(get_db)) -> MessageResponse:
    """Deletes the refresh token so it can no longer be used. Idempotent."""
    await db.execute(delete(RefreshToken).where(RefreshToken.token == data.refresh_token))
    await db.commit()
    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=UserDetailResponse, summary="Get the current user")
async def me(user: User = Depends(get_current_user)) -> UserDetailResponse:
    """Requires `Authorization: Bearer <access_token>`."""
    return UserDetailResponse.from_user(user)


@router.post(
    "/password/change",
    response_model=MessageResponse,
    summary="Change password (old password required)",
    responses={400: {"description": "Old password is incorrect"}},
)
async def change_password(
    data: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Verifies the old password, sets the new one and revokes all refresh tokens."""
    if not verify_password(data.old_password, user.hashed_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Old password is incorrect")

    user.hashed_password = hash_password(data.new_password)
    await db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    await db.commit()
    return MessageResponse(message="Password changed successfully")


@router.post(
    "/password/forgot",
    response_model=MessageResponse,
    summary="Request a password reset token",
)
async def forgot_password(
    data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    send_email: EmailSender = Depends(get_email_sender),
) -> MessageResponse:
    """Emails a reset token (valid for 1 hour) to an active account. The response
    is identical for unknown or inactive emails."""
    user = await db.scalar(
        select(User)
        .where(User.email == data.email)
        .options(selectinload(User.password_reset_token))
    )
    if user is not None and user.is_active:
        token = generate_token()
        if user.password_reset_token is None:
            user.password_reset_token = PasswordResetToken(token=token)
        else:
            user.password_reset_token.token = token
            user.password_reset_token.expires_at = expires_in(hours=1)()
        await db.commit()

        subject, body = build_password_reset_email(token)
        background_tasks.add_task(send_email, user.email, subject, body)

    return MessageResponse(message="If the account exists, a reset token has been sent")


@router.post(
    "/password/reset",
    response_model=MessageResponse,
    summary="Set a new password using a reset token",
    responses={400: {"description": "Token is invalid or expired"}},
)
async def reset_password(
    data: ResetPasswordRequest, db: AsyncSession = Depends(get_db)
) -> MessageResponse:
    """Sets a new password without the old one and revokes all refresh tokens."""
    reset = await db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token == data.token)
        .options(selectinload(PasswordResetToken.user))
    )
    if reset is None or reset.expires_at < datetime.now(UTC):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset token")

    reset.user.hashed_password = hash_password(data.new_password)
    await db.execute(delete(RefreshToken).where(RefreshToken.user_id == reset.user_id))
    await db.delete(reset)
    await db.commit()
    return MessageResponse(message="Password has been reset successfully")

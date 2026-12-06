from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.database import get_db
from src.dependencies import get_current_user, get_email_sender, get_payment_gateway
from src.models import User
from src.schemas.accounts import MessageResponse
from src.schemas.payments import PaymentListParams, PaymentListResponse, WebhookAck
from src.services import payments as payments_service
from src.services.email import EmailSender, build_payment_confirmation_email
from src.services.payment_gateway import PaymentGateway, PaymentGatewayError

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("", response_model=PaymentListResponse, summary="List my payments")
async def list_my_payments(
    params: Annotated[PaymentListParams, Query()],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaymentListResponse:
    """User's payment history (newest first) with optional `status` filter."""

    return await payments_service.list_payments(
        db,
        page=params.page,
        page_size=params.page_size,
        user_id=user.id,
        payment_status=params.status,
    )


@router.get("/success", response_model=MessageResponse, summary="Checkout success redirect")
async def payment_success(session_id: str | None = None) -> MessageResponse:
    """Post-checkout redirect URL; payment confirmation happens via webhook."""
    return MessageResponse(message="Thank you! Your payment is being confirmed.")


@router.get("/cancel", response_model=MessageResponse, summary="Checkout cancel redirect")
async def payment_cancel() -> MessageResponse:
    """Stripe redirect when the user leaves checkout. The order stays pending."""
    return MessageResponse(message="Payment was canceled. Your order is still pending.")


@router.post(
    "/webhook",
    response_model=WebhookAck,
    summary="Stripe webhook receiver",
    responses={400: {"description": "Missing or invalid Stripe signature"}},
)
async def stripe_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    stripe_signature: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    gateway: PaymentGateway = Depends(get_payment_gateway),
    send_email: EmailSender = Depends(get_email_sender),
) -> WebhookAck:
    """Idempotent Stripe webhook handler: verifies signature and marks orders paid or canceled."""
    if not stripe_signature:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing Stripe-Signature header")
    try:
        event = gateway.parse_webhook(await request.body(), stripe_signature)
    except PaymentGatewayError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))

    try:
        paid = await payments_service.process_event(db, event, gateway)
    except PaymentGatewayError:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Payment provider error")

    if paid:
        subject, body = build_payment_confirmation_email(
            paid.order_id, paid.movie_names, paid.total, settings.STRIPE_CURRENCY
        )
        background_tasks.add_task(send_email, paid.user_email, subject, body)
    return WebhookAck()

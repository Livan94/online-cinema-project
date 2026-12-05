from fastapi import APIRouter

from src.schemas.accounts import MessageResponse

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("/success", response_model=MessageResponse, summary="Checkout success redirect")
async def payment_success(session_id: str | None = None) -> MessageResponse:
    """Post-checkout redirect URL; payment confirmation happens via webhook."""

    return MessageResponse(message="Thank you! Your payment is being confirmed.")


@router.get("/cancel", response_model=MessageResponse, summary="Checkout cancel redirect")
async def payment_cancel() -> MessageResponse:
    return MessageResponse(message="Payment was canceled. Your order is still pending.")

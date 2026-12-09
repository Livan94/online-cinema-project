from collections.abc import Awaitable, Callable
from email.message import EmailMessage
from decimal import Decimal

import aiosmtplib

from src.config import settings

EmailSender = Callable[[str, str, str], Awaitable[None] | None]


async def send_email(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.EMAIL_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    await aiosmtplib.send(message, hostname=settings.SMTP_HOST, port=settings.SMTP_PORT)


def build_activation_email(token: str) -> tuple[str, str]:
    subject = "Activate your Online Cinema account"
    body = (
        "Welcome to Online Cinema!\n\n"
        f"Your activation token: {token}\n\n"
        "Send it to POST /api/v1/accounts/activate within 24 hours."
    )
    return subject, body


def build_password_reset_email(token: str) -> tuple[str, str]:
    subject = "Reset your Online Cinema password"
    body = (
        f"Your password reset token: {token}\n\n"
        "Send it with a new password to POST /api/v1/auth/password/reset within 1 hour.\n"
        "If you did not request this, ignore this email."
    )
    return subject, body


def build_reply_email(movie_name: str, reply_text: str, movie_id: int) -> tuple[str, str]:
    subject = f'New reply to your comment on "{movie_name}"'
    body = (
        f'Someone replied to your comment on "{movie_name}":\n\n{reply_text}\n\n'
        f"See the thread: GET /api/v1/movies/{movie_id}/comments"
    )
    return subject, body


def build_payment_confirmation_email(
    order_id: int, movie_names: list[str], total: Decimal, currency: str
) -> tuple[str, str]:
    movies = "\n".join(f"- {name}" for name in movie_names)
    subject = f"Payment confirmation for order #{order_id}"
    body = (
        "Thank you for your purchase!\n\n"
        f"Order #{order_id}:\n{movies}\n\n"
        f"Total: {total} {currency.upper()}"
    )
    return subject, body

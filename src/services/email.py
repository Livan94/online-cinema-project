from collections.abc import Awaitable, Callable
from email.message import EmailMessage

import aiosmtplib

from src.config import settings

EmailSender = Callable[[str, str, str], Awaitable[None]]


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

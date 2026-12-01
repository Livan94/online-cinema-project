import asyncio

from src.celery_app import celery_app
from src.services.email import send_email


@celery_app.task(
    name="emails.send",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_email_task(to: str, subject: str, body: str) -> None:
    asyncio.run(send_email(to, subject, body))


def queue_email(to: str, subject: str, body: str) -> None:
    send_email_task.delay(to, subject, body)

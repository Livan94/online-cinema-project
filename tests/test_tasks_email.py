from unittest.mock import AsyncMock, MagicMock

from src.celery_app import celery_app
from src.tasks.email import queue_email, send_email_task


def test_send_email_task_sends_email(monkeypatch):
    fake_send = AsyncMock()
    monkeypatch.setattr("src.tasks.email.send_email", fake_send)

    send_email_task("a@example.com", "Subject", "Body")

    fake_send.assert_awaited_once_with("a@example.com", "Subject", "Body")


def test_queue_email_dispatches_celery_task(monkeypatch):
    delay = MagicMock()
    monkeypatch.setattr(send_email_task, "delay", delay)

    queue_email("a@example.com", "Subject", "Body")

    delay.assert_called_once_with("a@example.com", "Subject", "Body")


def test_beat_schedule_contains_token_cleanup():
    entry = celery_app.conf.beat_schedule["cleanup-expired-tokens"]
    assert entry["task"] == "tokens.cleanup_expired"

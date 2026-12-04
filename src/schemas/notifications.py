from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.models import NotificationType


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: NotificationType
    actor_id: int
    movie_id: int
    comment_id: int
    reply_id: int | None
    is_read: bool
    created_at: datetime


class NotificationListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    unread_only: bool = False


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_count: int
    page: int
    page_size: int
    pages: int

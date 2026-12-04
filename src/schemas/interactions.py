from datetime import datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class ReactionType(str, Enum):
    LIKE = "like"
    DISLIKE = "dislike"


class ReactionRequest(BaseModel):
    reaction: ReactionType


class ReactionSummary(BaseModel):
    likes: int
    dislikes: int
    my_reaction: ReactionType | None = None


class RatingRequest(BaseModel):
    score: int = Field(ge=1, le=10)


class RatingSummary(BaseModel):
    average: float | None
    count: int
    my_score: int | None = None


CommentText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class CommentCreate(BaseModel):
    text: CommentText
    parent_id: int | None = Field(
        default=None, description="Id of a top-level comment to reply to"
    )


class CommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    movie_id: int
    user_id: int
    parent_id: int | None
    text: str
    created_at: datetime
    replies: list["CommentResponse"] = []
    likes_count: int = 0
    liked_by_me: bool = False


class CommentListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class CommentListResponse(BaseModel):
    items: list[CommentResponse]
    total: int
    page: int
    page_size: int
    pages: int


class CommentLikeSummary(BaseModel):
    likes_count: int
    liked_by_me: bool

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class NamedPayload(BaseModel):
    name: Name


class NamedResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class MovieCreate(BaseModel):
    name: Name
    year: int = Field(ge=1888, le=2100)
    time: int = Field(gt=0, description="Duration in minutes")
    imdb: float = Field(ge=0, le=10)
    votes: int = Field(ge=0)
    meta_score: float | None = Field(default=None, ge=0, le=100)
    gross: float | None = Field(default=None, ge=0)
    description: str = Field(min_length=1)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    certification_id: int
    genre_ids: list[int] = []
    director_ids: list[int] = []
    star_ids: list[int] = []


NON_NULLABLE_FIELDS = {
    "name",
    "year",
    "time",
    "imdb",
    "votes",
    "description",
    "price",
    "certification_id",
    "genre_ids",
    "director_ids",
    "star_ids",
}


class MovieUpdate(BaseModel):
    name: Name | None = None
    year: int | None = Field(default=None, ge=1888, le=2100)
    time: int | None = Field(default=None, gt=0)
    imdb: float | None = Field(default=None, ge=0, le=10)
    votes: int | None = Field(default=None, ge=0)
    meta_score: float | None = Field(default=None, ge=0, le=100)
    gross: float | None = Field(default=None, ge=0)
    description: str | None = Field(default=None, min_length=1)
    price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    certification_id: int | None = None
    genre_ids: list[int] | None = None
    director_ids: list[int] | None = None
    star_ids: list[int] | None = None

    @model_validator(mode="after")
    def forbid_null_for_required_fields(self) -> "MovieUpdate":
        nulls = [f for f in self.model_fields_set & NON_NULLABLE_FIELDS if getattr(self, f) is None]
        if nulls:
            raise ValueError(f"Fields cannot be null: {', '.join(sorted(nulls))}")
        return self


class MovieResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    uuid: UUID
    name: str
    year: int
    time: int
    imdb: float
    votes: int
    meta_score: float | None
    gross: float | None
    description: str
    price: Decimal
    certification: NamedResponse
    genres: list[NamedResponse]
    directors: list[NamedResponse]
    stars: list[NamedResponse]

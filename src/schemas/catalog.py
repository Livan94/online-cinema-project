from decimal import Decimal
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.movies import NamedResponse


class MovieSortField(str, Enum):
    ID = "id"
    NAME = "name"
    YEAR = "year"
    IMDB = "imdb"
    PRICE = "price"
    VOTES = "votes"


class SortOrder(str, Enum):
    ASC = "asc"
    DESC = "desc"


class MovieListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    q: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Search in title, description, actor and director names",
    )
    year: int | None = Field(default=None, ge=1888, le=2100)
    year_from: int | None = Field(default=None, ge=1888, le=2100)
    year_to: int | None = Field(default=None, ge=1888, le=2100)
    imdb_min: float | None = Field(default=None, ge=0, le=10)
    imdb_max: float | None = Field(default=None, ge=0, le=10)
    price_min: Decimal | None = Field(default=None, ge=0)
    price_max: Decimal | None = Field(default=None, ge=0)
    genre_id: int | None = None
    director_id: int | None = None
    star_id: int | None = None
    certification_id: int | None = None
    sort_by: MovieSortField = Field(
        default=MovieSortField.ID, description="`votes` is the popularity measure"
    )
    order: SortOrder = SortOrder.ASC

    @model_validator(mode="after")
    def check_ranges(self) -> "MovieListParams":
        pairs = (("year_from", "year_to"), ("imdb_min", "imdb_max"), ("price_min", "price_max"))
        for low, high in pairs:
            low_value, high_value = getattr(self, low), getattr(self, high)
            if low_value is not None and high_value is not None and low_value > high_value:
                raise ValueError(f"{low} must not exceed {high}")
        return self


class MovieListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    uuid: UUID
    name: str
    year: int
    time: int
    imdb: float
    votes: int
    price: Decimal
    certification: NamedResponse
    genres: list[NamedResponse]


class MovieListResponse(BaseModel):
    items: list[MovieListItem]
    total: int
    page: int
    page_size: int
    pages: int


class GenreWithCount(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    movies_count: int

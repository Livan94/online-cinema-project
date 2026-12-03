from decimal import Decimal

import pytest

from src.models import Certification, Director, Genre, Movie, Star

BASE = "/api/v1/movies"


@pytest.fixture
async def catalog(session_maker) -> dict[str, int]:
    pg13, rated_r = Certification(name="PG-13"), Certification(name="R")
    scifi, drama = Genre(name="Sci-Fi"), Genre(name="Drama")
    nolan, tarantino = Director(name="Christopher Nolan"), Director(name="Quentin Tarantino")
    dicaprio, pitt = Star(name="Leonardo DiCaprio"), Star(name="Brad Pitt")

    movies = [
        Movie(
            name="Inception", year=2010, time=148, imdb=8.8, votes=2_500_000,
            description="A thief who steals secrets through dreams.", price=Decimal("9.99"),
            certification=pg13, genres=[scifi], directors=[nolan], stars=[dicaprio],
        ),
        Movie(
            name="Interstellar", year=2014, time=169, imdb=8.7, votes=2_000_000,
            description="Explorers travel through a wormhole in space.", price=Decimal("12.50"),
            certification=pg13, genres=[scifi, drama], directors=[nolan], stars=[],
        ),
        Movie(
            name="Pulp Fiction", year=1994, time=154, imdb=8.9, votes=2_100_000,
            description="Intertwined crime stories in Los Angeles.", price=Decimal("7.00"),
            certification=rated_r, genres=[drama], directors=[tarantino], stars=[pitt],
        ),
        Movie(
            name="Once Upon a Time in Hollywood", year=2019, time=161, imdb=7.6, votes=800_000,
            description="An actor and his stunt double in 1969.", price=Decimal("11.00"),
            certification=rated_r, genres=[drama], directors=[tarantino], stars=[dicaprio, pitt],
        ),
    ]
    async with session_maker() as session:
        session.add_all(movies)
        await session.commit()

    return {
        "scifi": scifi.id, "drama": drama.id, "nolan": nolan.id, "tarantino": tarantino.id,
        "dicaprio": dicaprio.id, "pitt": pitt.id, "pg13": pg13.id, "r": rated_r.id,
    }


async def list_names(client, **params) -> list[str]:
    response = await client.get(BASE, params=params)
    assert response.status_code == 200, response.text
    return [movie["name"] for movie in response.json()["items"]]


async def test_catalog_is_public_and_returns_pagination_metadata(client, catalog):
    response = await client.get(BASE)

    assert response.status_code == 200
    body = response.json()
    assert (body["total"], body["page"], body["page_size"], body["pages"]) == (4, 1, 20, 1)
    item = body["items"][0]
    assert item["certification"]["name"] == "PG-13"
    assert [g["name"] for g in item["genres"]] == ["Sci-Fi"]
    assert "directors" not in item and "description" not in item


async def test_empty_catalog_returns_no_items(client):
    body = (await client.get(BASE)).json()
    assert body["items"] == [] and body["total"] == 0 and body["pages"] == 0


async def test_pagination_splits_results(client, catalog):
    first = await client.get(BASE, params={"page": 1, "page_size": 3})
    second = await client.get(BASE, params={"page": 2, "page_size": 3})
    beyond = await client.get(BASE, params={"page": 5, "page_size": 3})

    assert first.json()["pages"] == 2
    assert len(first.json()["items"]) == 3
    assert [m["name"] for m in second.json()["items"]] == ["Once Upon a Time in Hollywood"]
    assert beyond.json()["items"] == [] and beyond.json()["total"] == 4


@pytest.mark.parametrize(
    "params, expected",
    [
        ({"year": 2014}, ["Interstellar"]),
        ({"year_from": 2010, "year_to": 2014}, ["Inception", "Interstellar"]),
        ({"imdb_min": 8.8}, ["Inception", "Pulp Fiction"]),
        ({"imdb_max": 8.0}, ["Once Upon a Time in Hollywood"]),
        ({"price_max": 10}, ["Inception", "Pulp Fiction"]),
        ({"price_min": 11}, ["Interstellar", "Once Upon a Time in Hollywood"]),
    ],
)
async def test_scalar_filters(client, catalog, params, expected):
    assert await list_names(client, **params) == expected


@pytest.mark.parametrize(
    "param, key, expected",
    [
        ("genre_id", "scifi", ["Inception", "Interstellar"]),
        ("genre_id", "drama", ["Interstellar", "Pulp Fiction", "Once Upon a Time in Hollywood"]),
        ("director_id", "tarantino", ["Pulp Fiction", "Once Upon a Time in Hollywood"]),
        ("star_id", "dicaprio", ["Inception", "Once Upon a Time in Hollywood"]),
        ("certification_id", "r", ["Pulp Fiction", "Once Upon a Time in Hollywood"]),
    ],
)
async def test_relation_filters(client, catalog, param, key, expected):
    assert await list_names(client, **{param: catalog[key]}) == expected


@pytest.mark.parametrize(
    "sort_by, order, expected",
    [
        ("price", "asc", ["Pulp Fiction", "Inception", "Once Upon a Time in Hollywood", "Interstellar"]),
        ("price", "desc", ["Interstellar", "Once Upon a Time in Hollywood", "Inception", "Pulp Fiction"]),
        ("year", "desc", ["Once Upon a Time in Hollywood", "Interstellar", "Inception", "Pulp Fiction"]),
        ("votes", "desc", ["Inception", "Pulp Fiction", "Interstellar", "Once Upon a Time in Hollywood"]),
        ("name", "asc", ["Inception", "Interstellar", "Once Upon a Time in Hollywood", "Pulp Fiction"]),
    ],
)
async def test_sorting(client, catalog, sort_by, order, expected):
    assert await list_names(client, sort_by=sort_by, order=order) == expected


@pytest.mark.parametrize(
    "query, expected",
    [
        ("nolan", ["Inception", "Interstellar"]),
        ("DICAPRIO", ["Inception", "Once Upon a Time in Hollywood"]),
        ("wormhole", ["Interstellar"]),
        ("pulp", ["Pulp Fiction"]),
        ("1969", ["Once Upon a Time in Hollywood"]),
        ("nothing-matches", []),
        ("%", []),
        ("_", []),
    ],
)
async def test_search(client, catalog, query, expected):
    assert await list_names(client, q=query) == expected


async def test_filters_sorting_and_pagination_combine(client, catalog):
    response = await client.get(
        BASE,
        params={"genre_id": catalog["drama"], "sort_by": "year", "order": "desc", "page_size": 2},
    )

    body = response.json()
    assert [m["name"] for m in body["items"]] == ["Once Upon a Time in Hollywood", "Interstellar"]
    assert (body["total"], body["pages"]) == (3, 2)


@pytest.mark.parametrize(
    "params",
    [
        {"page": 0},
        {"page_size": 0},
        {"page_size": 101},
        {"sort_by": "rating"},
        {"order": "up"},
        {"imdb_min": 11},
        {"year_from": 2020, "year_to": 2010},
        {"price_min": 20, "price_max": 10},
        {"unknown": 1},
        {"q": ""},
    ],
)
async def test_invalid_query_params_return_422(client, params):
    response = await client.get(BASE, params=params)
    assert response.status_code == 422

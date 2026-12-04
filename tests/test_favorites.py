import pytest
from sqlalchemy import func, select

from src.models import Favorite

BASE = "/api/v1/favorites"


@pytest.fixture
async def movies(client, catalog) -> dict[str, int]:
    response = await client.get("/api/v1/movies", params={"page_size": 100})
    return {movie["name"]: movie["id"] for movie in response.json()["items"]}


async def add(client, headers, movie_id):
    response = await client.put(f"{BASE}/{movie_id}", headers=headers)
    assert response.status_code == 204


async def favorite_names(client, headers, **params) -> list[str]:
    response = await client.get(BASE, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return [movie["name"] for movie in response.json()["items"]]


@pytest.mark.parametrize("method", ["get", "put", "delete"])
async def test_favorites_require_authentication(client, movies, method):
    url = BASE if method == "get" else f"{BASE}/{movies['Inception']}"
    response = await getattr(client, method)(url)
    assert response.status_code in (401, 403)


async def test_favorites_are_empty_by_default(client, user_headers):
    body = (await client.get(BASE, headers=user_headers)).json()
    assert body["items"] == [] and body["total"] == 0


async def test_add_movie_to_favorites(client, movies, user_headers):
    await add(client, user_headers, movies["Inception"])
    assert await favorite_names(client, user_headers) == ["Inception"]


async def test_adding_twice_does_not_duplicate(client, movies, user_headers, session_maker):
    await add(client, user_headers, movies["Inception"])
    await add(client, user_headers, movies["Inception"])

    async with session_maker() as session:
        assert await session.scalar(select(func.count()).select_from(Favorite)) == 1


async def test_remove_movie_from_favorites(client, movies, user_headers):
    await add(client, user_headers, movies["Inception"])

    response = await client.delete(f"{BASE}/{movies['Inception']}", headers=user_headers)

    assert response.status_code == 204
    assert await favorite_names(client, user_headers) == []


async def test_removing_non_favorite_is_not_an_error(client, movies, user_headers):
    response = await client.delete(f"{BASE}/{movies['Inception']}", headers=user_headers)
    assert response.status_code == 204


async def test_unknown_movie_returns_404(client, user_headers):
    put = await client.put(f"{BASE}/999", headers=user_headers)
    delete = await client.delete(f"{BASE}/999", headers=user_headers)
    assert put.status_code == 404 and delete.status_code == 404


async def test_favorites_are_private_per_user(client, movies, user_headers, other_headers):
    await add(client, user_headers, movies["Inception"])
    await add(client, other_headers, movies["Pulp Fiction"])

    assert await favorite_names(client, user_headers) == ["Inception"]
    assert await favorite_names(client, other_headers) == ["Pulp Fiction"]


@pytest.fixture
async def three_favorites(client, movies, user_headers):
    for name in ("Inception", "Interstellar", "Pulp Fiction"):
        await add(client, user_headers, movies[name])


async def test_search_applies_only_to_favorites(client, three_favorites, user_headers):
    assert await favorite_names(client, user_headers, q="dicaprio") == ["Inception"]


async def test_filters_apply_only_to_favorites(client, three_favorites, catalog, user_headers):
    names = await favorite_names(client, user_headers, genre_id=catalog["drama"])
    assert names == ["Interstellar", "Pulp Fiction"]


async def test_sorting_applies_to_favorites(client, three_favorites, user_headers):
    names = await favorite_names(client, user_headers, sort_by="price", order="desc")
    assert names == ["Interstellar", "Inception", "Pulp Fiction"]


async def test_pagination_applies_to_favorites(client, three_favorites, user_headers):
    response = await client.get(BASE, params={"page_size": 2, "page": 2}, headers=user_headers)
    body = response.json()
    assert (body["total"], body["pages"], len(body["items"])) == (3, 2, 1)


async def test_invalid_query_returns_422(client, user_headers):
    response = await client.get(BASE, params={"page_size": 101}, headers=user_headers)
    assert response.status_code == 422


async def test_deleted_movie_disappears_from_favorites(
    client, movies, user_headers, moderator_headers
):
    await add(client, user_headers, movies["Inception"])

    await client.delete(f"/api/v1/movies/{movies['Inception']}", headers=moderator_headers)

    assert await favorite_names(client, user_headers) == []

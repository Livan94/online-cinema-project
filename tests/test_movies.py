from decimal import Decimal

import pytest

BASE = "/api/v1/movies"


@pytest.fixture
async def refs(client, moderator_headers) -> dict[str, int]:
    async def create(resource: str, name: str) -> int:
        response = await client.post(
            f"/api/v1/{resource}", json={"name": name}, headers=moderator_headers
        )
        return response.json()["id"]

    return {
        "certification": await create("certifications", "PG-13"),
        "genre": await create("genres", "Sci-Fi"),
        "director": await create("directors", "Christopher Nolan"),
        "star": await create("stars", "Leonardo DiCaprio"),
    }


def payload(refs: dict[str, int], **overrides) -> dict:
    return {
        "name": "Inception",
        "year": 2010,
        "time": 148,
        "imdb": 8.8,
        "votes": 2500000,
        "meta_score": 74,
        "gross": 836.8,
        "description": "A thief who steals secrets through dreams.",
        "price": "9.99",
        "certification_id": refs["certification"],
        "genre_ids": [refs["genre"]],
        "director_ids": [refs["director"]],
        "star_ids": [refs["star"]],
        **overrides,
    }


async def create_movie(client, headers, refs, **overrides):
    return await client.post(BASE, json=payload(refs, **overrides), headers=headers)


async def test_moderator_creates_movie_with_relations(client, moderator_headers, refs):
    response = await create_movie(client, moderator_headers, refs)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Inception"
    assert Decimal(body["price"]) == Decimal("9.99")
    assert body["uuid"]
    assert body["certification"]["name"] == "PG-13"
    assert [g["name"] for g in body["genres"]] == ["Sci-Fi"]
    assert [d["name"] for d in body["directors"]] == ["Christopher Nolan"]
    assert [s["name"] for s in body["stars"]] == ["Leonardo DiCaprio"]


async def test_movie_details_are_public(client, moderator_headers, refs):
    movie_id = (await create_movie(client, moderator_headers, refs)).json()["id"]

    response = await client.get(f"{BASE}/{movie_id}")

    assert response.status_code == 200
    assert response.json()["name"] == "Inception"


async def test_get_unknown_movie_returns_404(client):
    assert (await client.get(f"{BASE}/999")).status_code == 404


async def test_regular_user_cannot_create_movie(client, create_user, auth_headers, refs):
    await create_user()
    response = await create_movie(client, await auth_headers(), refs)
    assert response.status_code == 403


async def test_duplicate_movie_returns_409(client, moderator_headers, refs):
    await create_movie(client, moderator_headers, refs)
    response = await create_movie(client, moderator_headers, refs)
    assert response.status_code == 409


async def test_same_name_with_different_year_is_allowed(client, moderator_headers, refs):
    await create_movie(client, moderator_headers, refs)
    response = await create_movie(client, moderator_headers, refs, year=2011)
    assert response.status_code == 201


@pytest.mark.parametrize(
    "overrides",
    [{"certification_id": 999}, {"genre_ids": [999]}, {"director_ids": [999]}, {"star_ids": [999]}],
)
async def test_unknown_relation_id_returns_400(client, moderator_headers, refs, overrides):
    response = await create_movie(client, moderator_headers, refs, **overrides)
    assert response.status_code == 400


@pytest.mark.parametrize(
    "overrides",
    [{"imdb": 11}, {"price": "-1"}, {"price": "9.999"}, {"year": 1500}, {"time": 0}, {"name": " "}],
)
async def test_invalid_movie_data_returns_422(client, moderator_headers, refs, overrides):
    response = await create_movie(client, moderator_headers, refs, **overrides)
    assert response.status_code == 422


async def test_patch_updates_only_sent_fields(client, moderator_headers, refs):
    movie = (await create_movie(client, moderator_headers, refs)).json()

    response = await client.patch(
        f"{BASE}/{movie['id']}", json={"price": "12.50"}, headers=moderator_headers
    )

    assert response.status_code == 200
    body = response.json()
    assert Decimal(body["price"]) == Decimal("12.50")
    assert body["name"] == "Inception"
    assert len(body["genres"]) == 1


async def test_patch_replaces_and_clears_relations(client, moderator_headers, refs):
    movie = (await create_movie(client, moderator_headers, refs)).json()
    new_genre = (
        await client.post("/api/v1/genres", json={"name": "Thriller"}, headers=moderator_headers)
    ).json()["id"]

    replaced = await client.patch(
        f"{BASE}/{movie['id']}", json={"genre_ids": [new_genre]}, headers=moderator_headers
    )
    cleared = await client.patch(
        f"{BASE}/{movie['id']}", json={"star_ids": []}, headers=moderator_headers
    )

    assert [g["name"] for g in replaced.json()["genres"]] == ["Thriller"]
    assert cleared.json()["stars"] == []


async def test_patch_null_for_required_field_returns_422(client, moderator_headers, refs):
    movie = (await create_movie(client, moderator_headers, refs)).json()
    response = await client.patch(
        f"{BASE}/{movie['id']}", json={"name": None}, headers=moderator_headers
    )
    assert response.status_code == 422


async def test_patch_unknown_movie_returns_404(client, moderator_headers):
    response = await client.patch(f"{BASE}/999", json={"votes": 1}, headers=moderator_headers)
    assert response.status_code == 404


async def test_delete_movie(client, moderator_headers, refs):
    movie_id = (await create_movie(client, moderator_headers, refs)).json()["id"]

    response = await client.delete(f"{BASE}/{movie_id}", headers=moderator_headers)

    assert response.status_code == 204
    assert (await client.get(f"{BASE}/{movie_id}")).status_code == 404


async def test_delete_unknown_movie_returns_404(client, moderator_headers):
    assert (await client.delete(f"{BASE}/999", headers=moderator_headers)).status_code == 404


async def test_regular_user_cannot_delete_movie(
    client, create_user, auth_headers, moderator_headers, refs
):
    movie_id = (await create_movie(client, moderator_headers, refs)).json()["id"]
    await create_user()

    response = await client.delete(f"{BASE}/{movie_id}", headers=await auth_headers())

    assert response.status_code == 403


async def test_certification_in_use_cannot_be_deleted(client, moderator_headers, refs):
    await create_movie(client, moderator_headers, refs)
    response = await client.delete(
        f"/api/v1/certifications/{refs['certification']}", headers=moderator_headers
    )
    assert response.status_code == 409


async def test_deleting_genre_unlinks_it_from_movies(client, moderator_headers, refs):
    movie_id = (await create_movie(client, moderator_headers, refs)).json()["id"]

    response = await client.delete(f"/api/v1/genres/{refs['genre']}", headers=moderator_headers)

    assert response.status_code == 204
    movie = (await client.get(f"{BASE}/{movie_id}")).json()
    assert movie["genres"] == []

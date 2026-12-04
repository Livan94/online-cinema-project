from src.models import Genre

URL = "/api/v1/genres/with-counts"


async def test_empty_database_returns_empty_list(client):
    response = await client.get(URL)
    assert response.status_code == 200
    assert response.json() == []


async def test_genres_are_public_sorted_and_include_counts(client, catalog, session_maker):
    async with session_maker() as session:
        session.add(Genre(name="Horror"))
        await session.commit()

    response = await client.get(URL)

    assert response.status_code == 200
    assert [(g["name"], g["movies_count"]) for g in response.json()] == [
        ("Drama", 3),
        ("Horror", 0),
        ("Sci-Fi", 2),
    ]


async def test_counts_match_catalog_filter_totals(client, catalog):
    genres = (await client.get(URL)).json()

    for genre in genres:
        catalog_response = await client.get("/api/v1/movies", params={"genre_id": genre["id"]})
        assert catalog_response.json()["total"] == genre["movies_count"]


async def test_count_decreases_after_movie_is_deleted(client, catalog, moderator_headers):
    found = await client.get("/api/v1/movies", params={"q": "Inception"})
    movie_id = found.json()["items"][0]["id"]

    await client.delete(f"/api/v1/movies/{movie_id}", headers=moderator_headers)

    counts = {g["name"]: g["movies_count"] for g in (await client.get(URL)).json()}
    assert counts["Sci-Fi"] == 1


async def test_plain_genre_list_is_unchanged(client, catalog):
    response = await client.get("/api/v1/genres")
    assert response.status_code == 200
    assert set(response.json()[0]) == {"id", "name"}

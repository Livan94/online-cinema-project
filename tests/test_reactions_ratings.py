import pytest


@pytest.fixture
async def movie_id(client, catalog) -> int:
    response = await client.get("/api/v1/movies", params={"q": "Inception"})
    return response.json()["items"][0]["id"]


def reaction_url(movie_id: int) -> str:
    return f"/api/v1/movies/{movie_id}/reaction"


def rating_url(movie_id: int) -> str:
    return f"/api/v1/movies/{movie_id}/rating"


async def test_reaction_requires_authentication(client, movie_id):
    response = await client.put(reaction_url(movie_id), json={"reaction": "like"})
    assert response.status_code in (401, 403)


async def test_like_returns_summary(client, movie_id, user_headers):
    response = await client.put(
        reaction_url(movie_id), json={"reaction": "like"}, headers=user_headers
    )
    assert response.status_code == 200
    assert response.json() == {"likes": 1, "dislikes": 0, "my_reaction": "like"}


async def test_changing_reaction_replaces_previous_one(client, movie_id, user_headers):
    await client.put(reaction_url(movie_id), json={"reaction": "like"}, headers=user_headers)
    response = await client.put(
        reaction_url(movie_id), json={"reaction": "dislike"}, headers=user_headers
    )
    assert response.json() == {"likes": 0, "dislikes": 1, "my_reaction": "dislike"}


async def test_reactions_of_different_users_are_counted(
    client, movie_id, user_headers, other_headers
):
    await client.put(reaction_url(movie_id), json={"reaction": "like"}, headers=user_headers)
    await client.put(reaction_url(movie_id), json={"reaction": "dislike"}, headers=other_headers)

    anonymous = await client.get(reaction_url(movie_id))
    personal = await client.get(reaction_url(movie_id), headers=user_headers)

    assert anonymous.json() == {"likes": 1, "dislikes": 1, "my_reaction": None}
    assert personal.json()["my_reaction"] == "like"


async def test_remove_reaction_is_idempotent(client, movie_id, user_headers):
    await client.put(reaction_url(movie_id), json={"reaction": "like"}, headers=user_headers)

    first = await client.delete(reaction_url(movie_id), headers=user_headers)
    second = await client.delete(reaction_url(movie_id), headers=user_headers)

    expected = {"likes": 0, "dislikes": 0, "my_reaction": None}
    assert first.json() == expected and second.status_code == 200


async def test_invalid_reaction_returns_422(client, movie_id, user_headers):
    response = await client.put(
        reaction_url(movie_id), json={"reaction": "love"}, headers=user_headers
    )
    assert response.status_code == 422


async def test_reaction_on_unknown_movie_returns_404(client, user_headers):
    put = await client.put(reaction_url(999), json={"reaction": "like"}, headers=user_headers)
    get = await client.get(reaction_url(999))
    assert put.status_code == 404 and get.status_code == 404


async def test_rating_without_votes_is_empty(client, movie_id):
    response = await client.get(rating_url(movie_id))
    assert response.json() == {"average": None, "count": 0, "my_score": None}


async def test_rate_movie(client, movie_id, user_headers):
    response = await client.put(rating_url(movie_id), json={"score": 8}, headers=user_headers)
    assert response.status_code == 200
    assert response.json() == {"average": 8.0, "count": 1, "my_score": 8}


async def test_rerating_updates_instead_of_duplicating(client, movie_id, user_headers):
    await client.put(rating_url(movie_id), json={"score": 8}, headers=user_headers)
    response = await client.put(rating_url(movie_id), json={"score": 6}, headers=user_headers)
    assert response.json() == {"average": 6.0, "count": 1, "my_score": 6}


async def test_average_rating_of_two_users(client, movie_id, user_headers, other_headers):
    await client.put(rating_url(movie_id), json={"score": 8}, headers=user_headers)
    await client.put(rating_url(movie_id), json={"score": 5}, headers=other_headers)

    response = await client.get(rating_url(movie_id))

    assert response.json() == {"average": 6.5, "count": 2, "my_score": None}


@pytest.mark.parametrize("score", [0, 11, -1, 7.5, "ten"])
async def test_invalid_score_returns_422(client, movie_id, user_headers, score):
    response = await client.put(rating_url(movie_id), json={"score": score}, headers=user_headers)
    assert response.status_code == 422


async def test_remove_rating(client, movie_id, user_headers):
    await client.put(rating_url(movie_id), json={"score": 9}, headers=user_headers)
    response = await client.delete(rating_url(movie_id), headers=user_headers)
    assert response.json() == {"average": None, "count": 0, "my_score": None}


async def test_rating_requires_authentication_and_existing_movie(client, movie_id, user_headers):
    anonymous = await client.put(rating_url(movie_id), json={"score": 5})
    unknown = await client.put(rating_url(999), json={"score": 5}, headers=user_headers)
    assert anonymous.status_code in (401, 403)
    assert unknown.status_code == 404

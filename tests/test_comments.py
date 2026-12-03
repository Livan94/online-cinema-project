import pytest
from sqlalchemy import func, select

from src.models import Comment

COMMENTS_URL = "/api/v1/movies/{}/comments"


@pytest.fixture
async def movies(client, catalog) -> dict[str, int]:
    response = await client.get("/api/v1/movies", params={"page_size": 100})
    return {movie["name"]: movie["id"] for movie in response.json()["items"]}


async def post_comment(client, headers, movie_id, text="Great movie!", parent_id=None):
    payload = {"text": text}
    if parent_id is not None:
        payload["parent_id"] = parent_id
    return await client.post(COMMENTS_URL.format(movie_id), json=payload, headers=headers)


async def count_comments(session_maker) -> int:
    async with session_maker() as session:
        return await session.scalar(select(func.count()).select_from(Comment))


async def test_create_comment(client, movies, create_user, auth_headers):
    user = await create_user()
    response = await post_comment(client, await auth_headers(), movies["Inception"])

    assert response.status_code == 201
    body = response.json()
    assert body["movie_id"] == movies["Inception"]
    assert body["user_id"] == user.id
    assert body["parent_id"] is None
    assert body["text"] == "Great movie!"
    assert body["replies"] == []


async def test_comment_text_is_stripped(client, movies, user_headers):
    response = await post_comment(client, user_headers, movies["Inception"], text="  hi  ")
    assert response.json()["text"] == "hi"


async def test_comment_requires_authentication(client, movies):
    response = await client.post(COMMENTS_URL.format(movies["Inception"]), json={"text": "hi"})
    assert response.status_code in (401, 403)


@pytest.mark.parametrize("text", ["", "   ", "x" * 2001])
async def test_invalid_comment_text_returns_422(client, movies, user_headers, text):
    response = await post_comment(client, user_headers, movies["Inception"], text=text)
    assert response.status_code == 422


async def test_comment_on_unknown_movie_returns_404(client, user_headers):
    assert (await post_comment(client, user_headers, 999)).status_code == 404


async def test_reply_to_comment(client, movies, user_headers, other_headers):
    parent = (await post_comment(client, user_headers, movies["Inception"])).json()

    response = await post_comment(
        client, other_headers, movies["Inception"], text="Agree!", parent_id=parent["id"]
    )

    assert response.status_code == 201
    assert response.json()["parent_id"] == parent["id"]


async def test_reply_to_reply_returns_400(client, movies, user_headers):
    parent = (await post_comment(client, user_headers, movies["Inception"])).json()
    reply = (
        await post_comment(client, user_headers, movies["Inception"], parent_id=parent["id"])
    ).json()

    response = await post_comment(client, user_headers, movies["Inception"], parent_id=reply["id"])

    assert response.status_code == 400


async def test_reply_to_comment_of_another_movie_returns_404(client, movies, user_headers):
    parent = (await post_comment(client, user_headers, movies["Inception"])).json()
    response = await post_comment(
        client, user_headers, movies["Interstellar"], parent_id=parent["id"]
    )
    assert response.status_code == 404


async def test_reply_to_unknown_comment_returns_404(client, movies, user_headers):
    response = await post_comment(client, user_headers, movies["Inception"], parent_id=999)
    assert response.status_code == 404


async def test_list_returns_threads_newest_first(client, movies, user_headers, other_headers):
    movie_id = movies["Inception"]
    first = (await post_comment(client, user_headers, movie_id, text="first")).json()
    reply_one = (
        await post_comment(client, other_headers, movie_id, text="r1", parent_id=first["id"])
    ).json()
    second = (await post_comment(client, other_headers, movie_id, text="second")).json()
    reply_two = (
        await post_comment(client, user_headers, movie_id, text="r2", parent_id=first["id"])
    ).json()

    response = await client.get(COMMENTS_URL.format(movie_id))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [c["id"] for c in body["items"]] == [second["id"], first["id"]]
    assert [r["id"] for r in body["items"][1]["replies"]] == [reply_one["id"], reply_two["id"]]
    assert body["items"][0]["replies"] == []


async def test_comments_are_paginated(client, movies, user_headers):
    movie_id = movies["Inception"]
    for index in range(3):
        await post_comment(client, user_headers, movie_id, text=f"comment {index}")

    response = await client.get(COMMENTS_URL.format(movie_id), params={"page": 2, "page_size": 2})

    body = response.json()
    assert (body["total"], body["pages"], len(body["items"])) == (3, 2, 1)


async def test_list_for_movie_without_comments_is_empty(client, movies):
    body = (await client.get(COMMENTS_URL.format(movies["Inception"]))).json()
    assert body["items"] == [] and body["total"] == 0


async def test_list_for_unknown_movie_returns_404(client):
    assert (await client.get(COMMENTS_URL.format(999))).status_code == 404


async def test_author_can_delete_own_comment(client, movies, user_headers):
    comment = (await post_comment(client, user_headers, movies["Inception"])).json()
    response = await client.delete(f"/api/v1/comments/{comment['id']}", headers=user_headers)
    assert response.status_code == 204


async def test_other_user_cannot_delete_comment(client, movies, user_headers, other_headers):
    comment = (await post_comment(client, user_headers, movies["Inception"])).json()
    response = await client.delete(f"/api/v1/comments/{comment['id']}", headers=other_headers)
    assert response.status_code == 403


async def test_moderator_can_delete_any_comment(client, movies, user_headers, moderator_headers):
    comment = (await post_comment(client, user_headers, movies["Inception"])).json()
    response = await client.delete(f"/api/v1/comments/{comment['id']}", headers=moderator_headers)
    assert response.status_code == 204


async def test_delete_unknown_or_anonymous(client, movies, user_headers):
    comment = (await post_comment(client, user_headers, movies["Inception"])).json()
    unknown = await client.delete("/api/v1/comments/999", headers=user_headers)
    anonymous = await client.delete(f"/api/v1/comments/{comment['id']}")
    assert unknown.status_code == 404
    assert anonymous.status_code in (401, 403)


async def test_deleting_parent_removes_replies(client, movies, user_headers, session_maker):
    movie_id = movies["Inception"]
    parent = (await post_comment(client, user_headers, movie_id)).json()
    await post_comment(client, user_headers, movie_id, parent_id=parent["id"])

    await client.delete(f"/api/v1/comments/{parent['id']}", headers=user_headers)

    assert await count_comments(session_maker) == 0


async def test_deleting_movie_removes_its_comments(
    client, movies, user_headers, moderator_headers, session_maker
):
    movie_id = movies["Inception"]
    await post_comment(client, user_headers, movie_id)

    await client.delete(f"/api/v1/movies/{movie_id}", headers=moderator_headers)

    assert await count_comments(session_maker) == 0

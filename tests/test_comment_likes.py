LIKE_URL = "/api/v1/comments/{}/like"
COMMENTS_URL = "/api/v1/movies/{}/comments"


async def test_like_requires_authentication(client, movie_ids, user_headers, write_comment):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    response = await client.put(LIKE_URL.format(comment["id"]))
    assert response.status_code in (401, 403)


async def test_like_returns_summary(client, movie_ids, user_headers, other_headers, write_comment):
    comment = await write_comment(user_headers, movie_ids["Inception"])

    response = await client.put(LIKE_URL.format(comment["id"]), headers=other_headers)

    assert response.status_code == 200
    assert response.json() == {"likes_count": 1, "liked_by_me": True}


async def test_liking_twice_counts_once(
    client, movie_ids, user_headers, other_headers, write_comment
):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await client.put(LIKE_URL.format(comment["id"]), headers=other_headers)

    response = await client.put(LIKE_URL.format(comment["id"]), headers=other_headers)

    assert response.json()["likes_count"] == 1


async def test_likes_of_different_users_are_counted(
    client, movie_ids, user_headers, other_headers, write_comment
):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await client.put(LIKE_URL.format(comment["id"]), headers=user_headers)

    response = await client.put(LIKE_URL.format(comment["id"]), headers=other_headers)

    assert response.json()["likes_count"] == 2


async def test_unlike_is_idempotent(client, movie_ids, user_headers, other_headers, write_comment):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await client.put(LIKE_URL.format(comment["id"]), headers=other_headers)

    first = await client.delete(LIKE_URL.format(comment["id"]), headers=other_headers)
    second = await client.delete(LIKE_URL.format(comment["id"]), headers=other_headers)

    assert first.json() == {"likes_count": 0, "liked_by_me": False}
    assert second.status_code == 200


async def test_like_unknown_comment_returns_404(client, user_headers):
    put = await client.put(LIKE_URL.format(999), headers=user_headers)
    delete = await client.delete(LIKE_URL.format(999), headers=user_headers)
    assert put.status_code == 404 and delete.status_code == 404


async def test_new_comment_has_no_likes(client, movie_ids, user_headers, write_comment):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    assert comment["likes_count"] == 0 and comment["liked_by_me"] is False


async def test_comment_list_shows_likes_and_personal_state(
    client, movie_ids, user_headers, other_headers, write_comment
):
    movie_id = movie_ids["Inception"]
    top = await write_comment(user_headers, movie_id)
    reply = await write_comment(other_headers, movie_id, parent_id=top["id"])
    await client.put(LIKE_URL.format(top["id"]), headers=other_headers)
    await client.put(LIKE_URL.format(reply["id"]), headers=user_headers)

    anonymous = (await client.get(COMMENTS_URL.format(movie_id))).json()["items"][0]
    as_other = (await client.get(COMMENTS_URL.format(movie_id), headers=other_headers)).json()[
        "items"
    ][0]

    assert (anonymous["likes_count"], anonymous["liked_by_me"]) == (1, False)
    assert anonymous["replies"][0]["likes_count"] == 1
    assert as_other["liked_by_me"] is True
    assert as_other["replies"][0]["liked_by_me"] is False

URL = "/api/v1/notifications"


async def get_notifications(client, headers, **params) -> dict:
    response = await client.get(URL, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def user_id(client, headers) -> int:
    return (await client.get("/api/v1/auth/me", headers=headers)).json()["id"]


async def test_reply_creates_notification_for_comment_author(
    client, movie_ids, user_headers, other_headers, write_comment
):
    movie_id = movie_ids["Inception"]
    parent = await write_comment(user_headers, movie_id)
    reply = await write_comment(other_headers, movie_id, parent_id=parent["id"])

    body = await get_notifications(client, user_headers)

    assert (body["total"], body["unread_count"]) == (1, 1)
    item = body["items"][0]
    assert item["type"] == "reply"
    assert item["actor_id"] == await user_id(client, other_headers)
    assert (item["movie_id"], item["comment_id"], item["reply_id"]) == (
        movie_id,
        parent["id"],
        reply["id"],
    )
    assert item["is_read"] is False


async def test_reply_sends_email_to_comment_author(
    client, movie_ids, user_headers, other_headers, write_comment, sent_emails
):
    movie_id = movie_ids["Inception"]
    parent = await write_comment(user_headers, movie_id)

    await write_comment(other_headers, movie_id, text="Totally agree", parent_id=parent["id"])

    assert len(sent_emails) == 1
    to, subject, body = sent_emails[0]
    assert to == "user@example.com"
    assert "Inception" in subject and "Totally agree" in body


async def test_reply_to_own_comment_does_not_notify(
    client, movie_ids, user_headers, write_comment, sent_emails
):
    movie_id = movie_ids["Inception"]
    parent = await write_comment(user_headers, movie_id)
    await write_comment(user_headers, movie_id, parent_id=parent["id"])

    assert (await get_notifications(client, user_headers))["total"] == 0
    assert sent_emails == []


async def test_like_creates_notification_without_email(
    client, movie_ids, user_headers, other_headers, write_comment, sent_emails
):
    comment = await write_comment(user_headers, movie_ids["Inception"])

    await client.put(f"/api/v1/comments/{comment['id']}/like", headers=other_headers)

    item = (await get_notifications(client, user_headers))["items"][0]
    assert item["type"] == "comment_like"
    assert item["reply_id"] is None
    assert item["comment_id"] == comment["id"]
    assert sent_emails == []


async def test_repeated_likes_create_single_notification(
    client, movie_ids, user_headers, other_headers, write_comment
):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    like_url = f"/api/v1/comments/{comment['id']}/like"

    await client.put(like_url, headers=other_headers)
    await client.put(like_url, headers=other_headers)
    await client.delete(like_url, headers=other_headers)
    await client.put(like_url, headers=other_headers)

    assert (await get_notifications(client, user_headers))["total"] == 1


async def test_liking_own_comment_does_not_notify(client, movie_ids, user_headers, write_comment):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await client.put(f"/api/v1/comments/{comment['id']}/like", headers=user_headers)
    assert (await get_notifications(client, user_headers))["total"] == 0


async def test_notifications_are_private(
    client, movie_ids, user_headers, other_headers, write_comment
):
    parent = await write_comment(user_headers, movie_ids["Inception"])
    await write_comment(other_headers, movie_ids["Inception"], parent_id=parent["id"])

    assert (await get_notifications(client, other_headers))["total"] == 0


async def test_mark_one_as_read_and_filter_unread(
    client, movie_ids, user_headers, other_headers, write_comment
):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await write_comment(other_headers, movie_ids["Inception"], parent_id=comment["id"])
    await client.put(f"/api/v1/comments/{comment['id']}/like", headers=other_headers)
    first_id = (await get_notifications(client, user_headers))["items"][0]["id"]

    response = await client.post(f"{URL}/{first_id}/read", headers=user_headers)

    assert response.status_code == 204
    body = await get_notifications(client, user_headers, unread_only=True)
    assert (body["total"], body["unread_count"]) == (1, 1)
    assert all(not item["is_read"] for item in body["items"])


async def test_mark_all_as_read(client, movie_ids, user_headers, other_headers, write_comment):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await write_comment(other_headers, movie_ids["Inception"], parent_id=comment["id"])
    await client.put(f"/api/v1/comments/{comment['id']}/like", headers=other_headers)

    response = await client.post(f"{URL}/read-all", headers=user_headers)

    assert response.status_code == 204
    body = await get_notifications(client, user_headers)
    assert (body["total"], body["unread_count"]) == (2, 0)


async def test_cannot_mark_foreign_or_unknown_notification(
    client, movie_ids, user_headers, other_headers, write_comment
):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await client.put(f"/api/v1/comments/{comment['id']}/like", headers=other_headers)
    notification_id = (await get_notifications(client, user_headers))["items"][0]["id"]

    foreign = await client.post(f"{URL}/{notification_id}/read", headers=other_headers)
    unknown = await client.post(f"{URL}/999/read", headers=user_headers)

    assert foreign.status_code == 404 and unknown.status_code == 404


async def test_notifications_are_paginated(
    client, movie_ids, user_headers, other_headers, write_comment
):
    movie_id = movie_ids["Inception"]
    parent = await write_comment(user_headers, movie_id)
    for _ in range(3):
        await write_comment(other_headers, movie_id, parent_id=parent["id"])

    body = await get_notifications(client, user_headers, page=2, page_size=2)

    assert (body["total"], body["pages"], len(body["items"])) == (3, 2, 1)


async def test_deleting_comment_removes_its_notifications(
    client, movie_ids, user_headers, other_headers, write_comment
):
    comment = await write_comment(user_headers, movie_ids["Inception"])
    await client.put(f"/api/v1/comments/{comment['id']}/like", headers=other_headers)

    await client.delete(f"/api/v1/comments/{comment['id']}", headers=user_headers)

    assert (await get_notifications(client, user_headers))["total"] == 0


async def test_notifications_require_authentication(client):
    assert (await client.get(URL)).status_code in (401, 403)
    assert (await client.post(f"{URL}/read-all")).status_code in (401, 403)


async def test_invalid_query_returns_422(client, user_headers):
    response = await client.get(URL, params={"page_size": 0}, headers=user_headers)
    assert response.status_code == 422

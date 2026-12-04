from decimal import Decimal

import pytest
from sqlalchemy import func, select

from src.models import Cart

CART_URL = "/api/v1/cart"
ITEMS_URL = "/api/v1/cart/items"


async def add(client, headers, movie_id):
    return await client.post(ITEMS_URL, json={"movie_id": movie_id}, headers=headers)


@pytest.mark.parametrize(
    "method, url",
    [("get", CART_URL), ("post", ITEMS_URL), ("delete", f"{ITEMS_URL}/1"), ("delete", CART_URL)],
)
async def test_cart_requires_authentication(client, method, url):
    kwargs = {"json": {"movie_id": 1}} if method == "post" else {}
    response = await getattr(client, method)(url, **kwargs)
    assert response.status_code in (401, 403)


async def test_new_user_has_empty_cart(client, user_headers):
    body = (await client.get(CART_URL, headers=user_headers)).json()
    assert body["items"] == [] and body["items_count"] == 0
    assert Decimal(body["total_price"]) == Decimal("0.00")


async def test_add_movie_shows_details(client, movie_ids, user_headers):
    response = await add(client, user_headers, movie_ids["Inception"])

    assert response.status_code == 201
    body = response.json()
    assert body["items_count"] == 1
    item = body["items"][0]
    assert item["movie_id"] == movie_ids["Inception"]
    assert (item["name"], item["year"]) == ("Inception", 2010)
    assert Decimal(item["price"]) == Decimal("9.99")
    assert [g["name"] for g in item["genres"]] == ["Sci-Fi"]


async def test_total_price_and_order_of_items(client, movie_ids, user_headers):
    await add(client, user_headers, movie_ids["Pulp Fiction"])
    await add(client, user_headers, movie_ids["Inception"])

    body = (await client.get(CART_URL, headers=user_headers)).json()

    assert [i["name"] for i in body["items"]] == ["Pulp Fiction", "Inception"]
    assert Decimal(body["total_price"]) == Decimal("16.99")


async def test_adding_same_movie_twice_returns_409(client, movie_ids, user_headers):
    await add(client, user_headers, movie_ids["Inception"])

    response = await add(client, user_headers, movie_ids["Inception"])

    assert response.status_code == 409
    assert (await client.get(CART_URL, headers=user_headers)).json()["items_count"] == 1


async def test_add_unknown_movie_returns_404(client, user_headers):
    assert (await add(client, user_headers, 999)).status_code == 404


async def test_add_with_invalid_body_returns_422(client, user_headers):
    response = await client.post(ITEMS_URL, json={"movie_id": "abc"}, headers=user_headers)
    assert response.status_code == 422


async def test_user_has_a_single_cart(client, movie_ids, user_headers, session_maker):
    await add(client, user_headers, movie_ids["Inception"])
    await add(client, user_headers, movie_ids["Pulp Fiction"])

    async with session_maker() as session:
        assert await session.scalar(select(func.count()).select_from(Cart)) == 1


async def test_remove_movie_from_cart(client, movie_ids, user_headers):
    await add(client, user_headers, movie_ids["Inception"])

    response = await client.delete(f"{ITEMS_URL}/{movie_ids['Inception']}", headers=user_headers)

    assert response.status_code == 204
    assert (await client.get(CART_URL, headers=user_headers)).json()["items"] == []


async def test_remove_movie_that_is_not_in_cart_returns_404(client, movie_ids, user_headers):
    response = await client.delete(f"{ITEMS_URL}/{movie_ids['Inception']}", headers=user_headers)
    assert response.status_code == 404


async def test_clear_cart(client, movie_ids, user_headers):
    await add(client, user_headers, movie_ids["Inception"])
    await add(client, user_headers, movie_ids["Pulp Fiction"])

    first = await client.delete(CART_URL, headers=user_headers)
    second = await client.delete(CART_URL, headers=user_headers)

    assert first.status_code == 204 and second.status_code == 204
    assert (await client.get(CART_URL, headers=user_headers)).json()["items_count"] == 0


async def test_carts_are_private(client, movie_ids, user_headers, other_headers):
    await add(client, user_headers, movie_ids["Inception"])
    assert (await client.get(CART_URL, headers=other_headers)).json()["items_count"] == 0


async def test_moderator_can_view_user_cart(client, movie_ids, user_headers, moderator_headers):
    await add(client, user_headers, movie_ids["Inception"])
    user_id = (await client.get("/api/v1/auth/me", headers=user_headers)).json()["id"]

    response = await client.get(f"/api/v1/admin/carts/{user_id}", headers=moderator_headers)

    assert response.status_code == 200
    assert [i["name"] for i in response.json()["items"]] == ["Inception"]


async def test_moderator_sees_empty_cart_of_user_without_cart(
    client, user_headers, moderator_headers
):
    user_id = (await client.get("/api/v1/auth/me", headers=user_headers)).json()["id"]
    response = await client.get(f"/api/v1/admin/carts/{user_id}", headers=moderator_headers)
    assert response.json()["items_count"] == 0


async def test_admin_cart_view_is_forbidden_for_regular_users(client, user_headers):
    response = await client.get("/api/v1/admin/carts/1", headers=user_headers)
    assert response.status_code == 403


async def test_admin_cart_view_requires_authentication(client):
    assert (await client.get("/api/v1/admin/carts/1")).status_code in (401, 403)


async def test_admin_cart_view_for_unknown_user_returns_404(client, moderator_headers):
    response = await client.get("/api/v1/admin/carts/999", headers=moderator_headers)
    assert response.status_code == 404


async def test_deleting_movie_in_cart_requires_force(
    client, movie_ids, user_headers, other_headers, moderator_headers
):
    movie_id = movie_ids["Inception"]
    await add(client, user_headers, movie_id)
    await add(client, other_headers, movie_id)

    warning = await client.delete(f"/api/v1/movies/{movie_id}", headers=moderator_headers)

    assert warning.status_code == 409
    assert "2 user cart" in warning.json()["detail"]
    assert (await client.get(f"/api/v1/movies/{movie_id}")).status_code == 200


async def test_force_deleting_movie_removes_it_from_carts(
    client, movie_ids, user_headers, moderator_headers
):
    movie_id = movie_ids["Inception"]
    await add(client, user_headers, movie_id)

    response = await client.delete(
        f"/api/v1/movies/{movie_id}", params={"force": True}, headers=moderator_headers
    )

    assert response.status_code == 204
    assert (await client.get(CART_URL, headers=user_headers)).json()["items_count"] == 0


async def test_movie_not_in_any_cart_is_deleted_without_force(
    client, movie_ids, moderator_headers
):
    response = await client.delete(
        f"/api/v1/movies/{movie_ids['Inception']}", headers=moderator_headers
    )
    assert response.status_code == 204

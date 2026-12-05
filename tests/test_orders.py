from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from src.models import Movie, Order, OrderItem, OrderStatus

ORDERS_URL = "/api/v1/orders"
CART_URL = "/api/v1/cart"


async def me_id(client, headers) -> int:
    return (await client.get("/api/v1/auth/me", headers=headers)).json()["id"]


async def add_to_cart(client, headers, *movie_ids):
    for movie_id in movie_ids:
        response = await client.post(
            f"{CART_URL}/items", json={"movie_id": movie_id}, headers=headers
        )
        assert response.status_code == 201, response.text


async def insert_order(
    session_maker, user_id, movie_ids, status=OrderStatus.PAID, created_at=None
) -> int:
    async with session_maker() as session:
        rows = await session.execute(select(Movie.id, Movie.price).where(Movie.id.in_(movie_ids)))
        prices = dict(rows.all())
        extra = {"created_at": created_at} if created_at else {}
        order = Order(
            user_id=user_id,
            status=status,
            total_amount=sum(prices.values(), Decimal("0.00")),
            **extra,
        )
        session.add(order)
        await session.flush()
        session.add_all(
            [
                OrderItem(order_id=order.id, movie_id=movie_id, price_at_order=prices[movie_id])
                for movie_id in movie_ids
            ]
        )
        await session.commit()
        return order.id


async def place_order(client, headers):
    return await client.post(ORDERS_URL, headers=headers)


@pytest.mark.parametrize(
    "method, url",
    [
        ("post", ORDERS_URL),
        ("get", ORDERS_URL),
        ("get", f"{ORDERS_URL}/1"),
        ("post", f"{ORDERS_URL}/1/cancel"),
        ("get", "/api/v1/purchases"),
    ],
)
async def test_orders_require_authentication(client, method, url):
    response = await getattr(client, method)(url)
    assert response.status_code in (401, 403)


async def test_empty_cart_returns_400(client, user_headers):
    assert (await place_order(client, user_headers)).status_code == 400


async def test_create_order_from_cart(client, movie_ids, user_headers):
    await add_to_cart(client, user_headers, movie_ids["Pulp Fiction"], movie_ids["Inception"])

    response = await place_order(client, user_headers)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending"
    assert Decimal(body["total_amount"]) == Decimal("16.99")
    assert [item["name"] for item in body["items"]] == ["Pulp Fiction", "Inception"]
    assert Decimal(body["items"][0]["price_at_order"]) == Decimal("7.00")
    assert body["excluded_movies"] == []


async def test_cart_is_kept_after_placing_order(client, movie_ids, user_headers):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    await place_order(client, user_headers)
    assert (await client.get(CART_URL, headers=user_headers)).json()["items_count"] == 1


async def test_order_keeps_price_snapshot(client, movie_ids, user_headers, moderator_headers):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    order = (await place_order(client, user_headers)).json()

    await client.patch(
        f"/api/v1/movies/{movie_ids['Inception']}",
        json={"price": "20.00"},
        headers=moderator_headers,
    )

    body = (await client.get(f"{ORDERS_URL}/{order['id']}", headers=user_headers)).json()
    assert Decimal(body["items"][0]["price_at_order"]) == Decimal("9.99")
    assert Decimal(body["total_amount"]) == Decimal("9.99")


async def test_purchased_movies_are_excluded_and_removed_from_cart(
    client, movie_ids, user_headers, session_maker
):
    await add_to_cart(client, user_headers, movie_ids["Pulp Fiction"], movie_ids["Inception"])
    user_id = await me_id(client, user_headers)
    await insert_order(session_maker, user_id, [movie_ids["Pulp Fiction"]])

    response = await place_order(client, user_headers)

    assert response.status_code == 201
    body = response.json()
    assert [item["name"] for item in body["items"]] == ["Inception"]
    assert Decimal(body["total_amount"]) == Decimal("9.99")
    assert body["excluded_movies"] == [
        {
            "movie_id": movie_ids["Pulp Fiction"],
            "name": "Pulp Fiction",
            "reason": "Already purchased",
        }
    ]
    cart = (await client.get(CART_URL, headers=user_headers)).json()
    assert [item["name"] for item in cart["items"]] == ["Inception"]


async def test_order_with_only_purchased_movies_returns_400(
    client, movie_ids, user_headers, session_maker
):
    await add_to_cart(client, user_headers, movie_ids["Pulp Fiction"])
    user_id = await me_id(client, user_headers)
    await insert_order(session_maker, user_id, [movie_ids["Pulp Fiction"]])

    response = await place_order(client, user_headers)

    assert response.status_code == 400
    assert "Pulp Fiction" in response.json()["detail"]
    async with session_maker() as session:
        assert await session.scalar(select(func.count()).select_from(Order)) == 1


async def test_second_pending_order_with_same_movies_returns_409(
    client, movie_ids, user_headers, session_maker
):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    await place_order(client, user_headers)

    response = await place_order(client, user_headers)

    assert response.status_code == 409
    assert "Inception" in response.json()["detail"]
    async with session_maker() as session:
        assert await session.scalar(select(func.count()).select_from(Order)) == 1


async def test_can_place_order_again_after_cancel(client, movie_ids, user_headers):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    first = (await place_order(client, user_headers)).json()
    await client.post(f"{ORDERS_URL}/{first['id']}/cancel", headers=user_headers)

    response = await place_order(client, user_headers)

    assert response.status_code == 201
    assert response.json()["id"] != first["id"]


async def test_other_users_can_order_the_same_movie(
    client, movie_ids, user_headers, other_headers
):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    await add_to_cart(client, other_headers, movie_ids["Inception"])

    assert (await place_order(client, user_headers)).status_code == 201
    assert (await place_order(client, other_headers)).status_code == 201


async def test_list_orders_newest_first_with_filters(client, movie_ids, user_headers):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    first = (await place_order(client, user_headers)).json()
    await client.post(f"{ORDERS_URL}/{first['id']}/cancel", headers=user_headers)
    second = (await place_order(client, user_headers)).json()

    body = (await client.get(ORDERS_URL, headers=user_headers)).json()
    pending = (await client.get(ORDERS_URL, params={"status": "pending"}, headers=user_headers)).json()
    paged = (await client.get(ORDERS_URL, params={"page_size": 1, "page": 2}, headers=user_headers)).json()

    assert [o["id"] for o in body["items"]] == [second["id"], first["id"]]
    assert body["items"][0]["items"][0]["name"] == "Inception"
    assert [o["id"] for o in pending["items"]] == [second["id"]]
    assert (paged["total"], paged["pages"], paged["items"][0]["id"]) == (2, 2, first["id"])


async def test_orders_are_private(client, movie_ids, user_headers, other_headers):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    order = (await place_order(client, user_headers)).json()

    assert (await client.get(ORDERS_URL, headers=other_headers)).json()["total"] == 0
    assert (await client.get(f"{ORDERS_URL}/{order['id']}", headers=other_headers)).status_code == 404
    assert (await client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=other_headers)).status_code == 404


async def test_unknown_order_returns_404(client, user_headers):
    assert (await client.get(f"{ORDERS_URL}/999", headers=user_headers)).status_code == 404


@pytest.mark.parametrize("params", [{"status": "done"}, {"page_size": 0}, {"unknown": 1}])
async def test_invalid_order_query_returns_422(client, user_headers, params):
    response = await client.get(ORDERS_URL, params=params, headers=user_headers)
    assert response.status_code == 422


async def test_cancel_pending_order(client, movie_ids, user_headers):
    await add_to_cart(client, user_headers, movie_ids["Inception"])
    order = (await place_order(client, user_headers)).json()

    response = await client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=user_headers)
    again = await client.post(f"{ORDERS_URL}/{order['id']}/cancel", headers=user_headers)

    assert response.status_code == 200 and response.json()["status"] == "canceled"
    assert again.status_code == 409


async def test_paid_order_can_only_be_canceled_via_refund(
    client, movie_ids, user_headers, session_maker
):
    user_id = await me_id(client, user_headers)
    order_id = await insert_order(session_maker, user_id, [movie_ids["Inception"]])

    response = await client.post(f"{ORDERS_URL}/{order_id}/cancel", headers=user_headers)

    assert response.status_code == 409
    assert "refund" in response.json()["detail"]


async def test_purchased_movie_cannot_be_added_to_cart(
    client, movie_ids, user_headers, session_maker
):
    user_id = await me_id(client, user_headers)
    await insert_order(session_maker, user_id, [movie_ids["Inception"]])

    response = await client.post(
        f"{CART_URL}/items", json={"movie_id": movie_ids["Inception"]}, headers=user_headers
    )

    assert response.status_code == 409
    assert "already purchased" in response.json()["detail"]


async def test_purchases_contain_only_paid_movies(client, movie_ids, user_headers, session_maker):
    user_id = await me_id(client, user_headers)
    await insert_order(session_maker, user_id, [movie_ids["Inception"]], OrderStatus.PAID)
    await insert_order(session_maker, user_id, [movie_ids["Pulp Fiction"]], OrderStatus.PENDING)
    await insert_order(session_maker, user_id, [movie_ids["Interstellar"]], OrderStatus.CANCELED)

    body = (await client.get("/api/v1/purchases", headers=user_headers)).json()
    searched = (
        await client.get("/api/v1/purchases", params={"q": "pulp"}, headers=user_headers)
    ).json()

    assert [m["name"] for m in body["items"]] == ["Inception"]
    assert searched["items"] == []


async def test_purchased_movie_cannot_be_deleted_even_with_force(
    client, movie_ids, user_headers, moderator_headers, session_maker
):
    user_id = await me_id(client, user_headers)
    await insert_order(session_maker, user_id, [movie_ids["Inception"]])

    response = await client.delete(
        f"/api/v1/movies/{movie_ids['Inception']}",
        params={"force": True},
        headers=moderator_headers,
    )

    assert response.status_code == 409
    assert "purchased" in response.json()["detail"]
    assert (await client.get(f"/api/v1/movies/{movie_ids['Inception']}")).status_code == 200


async def test_movie_in_pending_order_can_be_deleted(
    client, movie_ids, user_headers, moderator_headers, session_maker
):
    user_id = await me_id(client, user_headers)
    order_id = await insert_order(
        session_maker,
        user_id,
        [movie_ids["Inception"], movie_ids["Pulp Fiction"]],
        OrderStatus.PENDING,
    )

    response = await client.delete(
        f"/api/v1/movies/{movie_ids['Inception']}", headers=moderator_headers
    )

    assert response.status_code == 204
    order = (await client.get(f"{ORDERS_URL}/{order_id}", headers=user_headers)).json()
    assert [item["name"] for item in order["items"]] == ["Pulp Fiction"]


ADMIN_URL = "/api/v1/admin/orders"


@pytest.fixture
async def seeded_orders(client, movie_ids, user_headers, other_headers, session_maker):
    user_id = await me_id(client, user_headers)
    other_id = await me_id(client, other_headers)
    january = datetime(2026, 1, 10, 23, 0, tzinfo=UTC)
    february = datetime(2026, 2, 10, 12, 0, tzinfo=UTC)
    return {
        "user_id": user_id,
        "other_id": other_id,
        "january": await insert_order(
            session_maker, user_id, [movie_ids["Inception"]], OrderStatus.PAID, january
        ),
        "february": await insert_order(
            session_maker, other_id, [movie_ids["Pulp Fiction"]], OrderStatus.PENDING, february
        ),
    }


async def admin_order_ids(client, headers, **params) -> list[int]:
    response = await client.get(ADMIN_URL, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return [order["id"] for order in response.json()["items"]]


async def test_moderator_sees_all_orders(client, seeded_orders, moderator_headers):
    ids = await admin_order_ids(client, moderator_headers)
    assert ids == [seeded_orders["february"], seeded_orders["january"]]


async def test_moderator_filters_by_user_and_status(client, seeded_orders, moderator_headers):
    by_user = await admin_order_ids(client, moderator_headers, user_id=seeded_orders["other_id"])
    by_status = await admin_order_ids(client, moderator_headers, status="paid")
    assert by_user == [seeded_orders["february"]]
    assert by_status == [seeded_orders["january"]]


async def test_moderator_filters_by_dates_inclusively(client, seeded_orders, moderator_headers):
    from_february = await admin_order_ids(client, moderator_headers, created_from="2026-02-01")
    until_january_10 = await admin_order_ids(client, moderator_headers, created_to="2026-01-10")
    assert from_february == [seeded_orders["february"]]
    assert until_january_10 == [seeded_orders["january"]]


async def test_admin_orders_reject_invalid_date_range(client, moderator_headers):
    response = await client.get(
        ADMIN_URL,
        params={"created_from": "2026-03-01", "created_to": "2026-02-01"},
        headers=moderator_headers,
    )
    assert response.status_code == 422


async def test_admin_orders_forbidden_for_regular_users(client, user_headers):
    assert (await client.get(ADMIN_URL, headers=user_headers)).status_code == 403


async def test_admin_orders_require_authentication(client):
    assert (await client.get(ADMIN_URL)).status_code in (401, 403)

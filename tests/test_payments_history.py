from datetime import UTC, datetime
from decimal import Decimal

import pytest

from src.models import OrderStatus, PaymentStatus
from tests.helpers import insert_order, insert_payment, me_id

PAYMENTS_URL = "/api/v1/payments"
ADMIN_URL = "/api/v1/admin/payments"


@pytest.fixture
async def seeded_payments(client, movie_ids, user_headers, other_headers, session_maker) -> dict:
    user_id = await me_id(client, user_headers)
    other_id = await me_id(client, other_headers)
    january = datetime(2026, 1, 10, 23, 0, tzinfo=UTC)
    february = datetime(2026, 2, 10, 12, 0, tzinfo=UTC)
    paid = await insert_order(
        session_maker, user_id, [movie_ids["Inception"]], OrderStatus.PAID, january
    )
    refunded = await insert_order(
        session_maker, other_id, [movie_ids["Pulp Fiction"]], OrderStatus.CANCELED, february
    )
    pending = await insert_order(
        session_maker, user_id, [movie_ids["Interstellar"]], OrderStatus.PENDING, february
    )
    return {
        "user_id": user_id,
        "other_id": other_id,
        "successful": await insert_payment(
            session_maker, user_id, paid, PaymentStatus.SUCCESSFUL, january
        ),
        "refunded": await insert_payment(
            session_maker, other_id, refunded, PaymentStatus.REFUNDED, february
        ),
        "canceled": await insert_payment(
            session_maker, user_id, pending, PaymentStatus.CANCELED, february, with_items=False
        ),
    }


async def payment_ids(client, url: str, headers, **params) -> list[int]:
    response = await client.get(url, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return [payment["id"] for payment in response.json()["items"]]


@pytest.mark.parametrize("url", [PAYMENTS_URL, ADMIN_URL])
async def test_payment_lists_require_authentication(client, url):
    assert (await client.get(url)).status_code in (401, 403)


async def test_user_sees_own_payments_newest_first(client, seeded_payments, user_headers):
    body = (await client.get(PAYMENTS_URL, headers=user_headers)).json()

    canceled, successful = body["items"]
    assert [canceled["id"], successful["id"]] == [
        seeded_payments["canceled"],
        seeded_payments["successful"],
    ]
    assert canceled["status"] == "canceled"
    assert Decimal(canceled["amount"]) == Decimal("12.50")
    assert canceled["items"] == []
    assert successful["status"] == "successful"
    assert [(i["name"], Decimal(i["price_at_payment"])) for i in successful["items"]] == [
        ("Inception", Decimal("9.99"))
    ]
    assert body["total"] == 2


async def test_user_filters_and_paginates_payments(client, seeded_payments, user_headers):
    only_successful = await payment_ids(client, PAYMENTS_URL, user_headers, status="successful")
    paged = (
        await client.get(PAYMENTS_URL, params={"page_size": 1, "page": 2}, headers=user_headers)
    ).json()

    assert only_successful == [seeded_payments["successful"]]
    assert [p["id"] for p in paged["items"]] == [seeded_payments["successful"]]
    assert (paged["total"], paged["pages"]) == (2, 2)


async def test_payments_are_private(client, seeded_payments, other_headers):
    assert await payment_ids(client, PAYMENTS_URL, other_headers) == [seeded_payments["refunded"]]


@pytest.mark.parametrize("params", [{"status": "done"}, {"page_size": 0}, {"unknown": 1}])
async def test_invalid_payment_query_returns_422(client, user_headers, params):
    response = await client.get(PAYMENTS_URL, params=params, headers=user_headers)
    assert response.status_code == 422


async def test_moderator_sees_all_payments(client, seeded_payments, moderator_headers):
    ids = await payment_ids(client, ADMIN_URL, moderator_headers)
    assert ids == [
        seeded_payments["canceled"],
        seeded_payments["refunded"],
        seeded_payments["successful"],
    ]


async def test_moderator_filters_by_user_and_status(client, seeded_payments, moderator_headers):
    by_user = await payment_ids(
        client, ADMIN_URL, moderator_headers, user_id=seeded_payments["other_id"]
    )
    by_status = await payment_ids(client, ADMIN_URL, moderator_headers, status="successful")
    assert by_user == [seeded_payments["refunded"]]
    assert by_status == [seeded_payments["successful"]]


async def test_moderator_filters_by_dates_inclusively(client, seeded_payments, moderator_headers):
    from_february = await payment_ids(
        client, ADMIN_URL, moderator_headers, created_from="2026-02-01"
    )
    until_january_10 = await payment_ids(
        client, ADMIN_URL, moderator_headers, created_to="2026-01-10"
    )
    assert from_february == [seeded_payments["canceled"], seeded_payments["refunded"]]
    assert until_january_10 == [seeded_payments["successful"]]


async def test_admin_payments_reject_invalid_date_range(client, moderator_headers):
    response = await client.get(
        ADMIN_URL,
        params={"created_from": "2026-03-01", "created_to": "2026-02-01"},
        headers=moderator_headers,
    )
    assert response.status_code == 422


async def test_admin_payments_forbidden_for_regular_users(client, user_headers):
    assert (await client.get(ADMIN_URL, headers=user_headers)).status_code == 403

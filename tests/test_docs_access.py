import base64

import pytest

from src.models import UserGroupEnum

DOC_URLS = ["/docs", "/redoc", "/openapi.json"]
PASSWORD = "Str0ng!Pass"


def basic(email: str, password: str = PASSWORD) -> dict[str, str]:
    credentials = base64.b64encode(f"{email}:{password}".encode()).decode()
    return {"Authorization": f"Basic {credentials}"}


@pytest.mark.parametrize("url", DOC_URLS)
async def test_docs_require_authentication(client, url):
    response = await client.get(url)

    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Basic")


@pytest.mark.parametrize("url", DOC_URLS)
@pytest.mark.parametrize("group", list(UserGroupEnum))
async def test_docs_are_available_to_every_role(client, create_user, url, group):
    email = f"{group.name.lower()}@example.com"
    await create_user(email, group=group)

    response = await client.get(url, headers=basic(email))

    assert response.status_code == 200


async def test_openapi_schema_is_served_as_json(client, user_headers):
    response = await client.get("/openapi.json", headers=user_headers)

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Online Cinema API"


@pytest.mark.parametrize("url, marker", [("/docs", "swagger"), ("/redoc", "redoc")])
async def test_docs_pages_render(client, user_headers, url, marker):
    response = await client.get(url, headers=user_headers)

    assert marker in response.text.lower()


@pytest.mark.parametrize(
    "headers",
    [
        basic("user@example.com", "Wrong!Pass1"),
        basic("ghost@example.com"),
        {"Authorization": "Basic !!!"},
    ],
)
async def test_invalid_basic_credentials_are_rejected(client, create_user, headers):
    await create_user("user@example.com")

    assert (await client.get("/docs", headers=headers)).status_code == 401


async def test_inactive_user_is_rejected(client, create_user):
    await create_user("inactive@example.com", is_active=False)

    response = await client.get("/docs", headers=basic("inactive@example.com"))

    assert response.status_code == 401


async def test_refresh_token_is_not_accepted(client, create_user):
    await create_user("user@example.com")
    login = await client.post(
        "/api/v1/auth/login", json={"email": "user@example.com", "password": PASSWORD}
    )

    response = await client.get(
        "/openapi.json", headers={"Authorization": f"Bearer {login.json()['refresh_token']}"}
    )

    assert response.status_code == 401


async def test_docs_routes_are_hidden_from_the_schema(client, user_headers):
    paths = (await client.get("/openapi.json", headers=user_headers)).json()["paths"]

    assert not {"/docs", "/redoc", "/openapi.json"} & paths.keys()


async def test_health_checks_stay_public(client):
    assert (await client.get("/health")).status_code == 200

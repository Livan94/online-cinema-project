import pytest

RESOURCES = ["genres", "stars", "directors", "certifications"]


def url(resource: str) -> str:
    return f"/api/v1/{resource}"


@pytest.mark.parametrize("resource", RESOURCES)
async def test_moderator_creates_and_lists_items(client, moderator_headers, resource):
    response = await client.post(
        url(resource), json={"name": "  Drama  "}, headers=moderator_headers
    )
    assert response.status_code == 201
    assert response.json()["name"] == "Drama"

    listing = await client.get(url(resource))
    assert listing.status_code == 200
    assert [item["name"] for item in listing.json()] == ["Drama"]


@pytest.mark.parametrize("resource", RESOURCES)
async def test_duplicate_name_returns_409(client, moderator_headers, resource):
    await client.post(url(resource), json={"name": "Drama"}, headers=moderator_headers)
    response = await client.post(url(resource), json={"name": "Drama"}, headers=moderator_headers)
    assert response.status_code == 409


@pytest.mark.parametrize("resource", RESOURCES)
async def test_blank_name_returns_422(client, moderator_headers, resource):
    response = await client.post(url(resource), json={"name": "   "}, headers=moderator_headers)
    assert response.status_code == 422


@pytest.mark.parametrize("resource", RESOURCES)
async def test_rename_item(client, moderator_headers, resource):
    created = (
        await client.post(url(resource), json={"name": "Old"}, headers=moderator_headers)
    ).json()

    response = await client.put(
        f"{url(resource)}/{created['id']}", json={"name": "New"}, headers=moderator_headers
    )

    assert response.status_code == 200
    assert response.json() == {"id": created["id"], "name": "New"}


@pytest.mark.parametrize("resource", RESOURCES)
async def test_rename_unknown_item_returns_404(client, moderator_headers, resource):
    response = await client.put(
        f"{url(resource)}/999", json={"name": "X"}, headers=moderator_headers
    )
    assert response.status_code == 404


@pytest.mark.parametrize("resource", RESOURCES)
async def test_delete_item(client, moderator_headers, resource):
    created = (
        await client.post(url(resource), json={"name": "Temp"}, headers=moderator_headers)
    ).json()

    response = await client.delete(f"{url(resource)}/{created['id']}", headers=moderator_headers)

    assert response.status_code == 204
    assert (await client.get(url(resource))).json() == []


@pytest.mark.parametrize("resource", RESOURCES)
async def test_regular_user_cannot_create_items(client, create_user, auth_headers, resource):
    await create_user()
    response = await client.post(
        url(resource), json={"name": "Drama"}, headers=await auth_headers()
    )
    assert response.status_code == 403


@pytest.mark.parametrize("resource", RESOURCES)
async def test_anonymous_cannot_create_items(client, resource):
    response = await client.post(url(resource), json={"name": "Drama"})
    assert response.status_code in (401, 403)

import pytest

EXPLICIT_PUBLIC_401 = {("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/refresh")}


@pytest.fixture
async def schema(client, user_headers) -> dict:
    return (await client.get("/openapi.json", headers=user_headers)).json()


def operations(schema: dict) -> list[tuple[str, str, dict]]:
    return [
        (method.upper(), path, operation)
        for path, methods in schema["paths"].items()
        for method, operation in methods.items()
    ]


async def test_schema_uses_openapi_3_and_has_description(schema):
    assert schema["openapi"].startswith("3.")
    assert schema["info"]["description"]


async def test_every_operation_has_summary_and_description(schema):
    missing = [
        f"{method} {path}"
        for method, path, op in operations(schema)
        if not (op.get("summary") and op.get("description"))
    ]
    assert missing == []


async def test_every_used_tag_is_described(schema):
    described = {tag["name"] for tag in schema["tags"] if tag.get("description")}
    used = {tag for _, _, op in operations(schema) for tag in op["tags"]}
    assert used <= described


async def test_secured_operations_document_401(schema):
    missing = [
        f"{method} {path}"
        for method, path, op in operations(schema)
        if op.get("security") and "401" not in op["responses"]
    ]
    assert missing == []


async def test_public_operations_do_not_document_401(schema):
    wrong = [
        f"{method} {path}"
        for method, path, op in operations(schema)
        if not op.get("security")
        and "401" in op["responses"]
        and (method, path) not in EXPLICIT_PUBLIC_401
    ]
    assert wrong == []


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", "/api/v1/movies"),
        ("get", "/api/v1/admin/orders"),
        ("get", "/api/v1/admin/payments"),
        ("patch", "/api/v1/admin/users/{user_id}/group"),
    ],
)
async def test_role_protected_operations_document_403(schema, method, path):
    assert "403" in schema["paths"][path][method]["responses"]


async def test_explicit_responses_are_not_overwritten(schema):
    responses = schema["paths"]["/api/v1/comments/{comment_id}"]["delete"]["responses"]
    assert responses["403"]["description"] == "Not the author and not a moderator"


async def test_optional_token_is_documented_as_optional(schema):
    responses = schema["paths"]["/api/v1/movies/{movie_id}/rating"]["get"]["responses"]
    assert "optional" in responses["401"]["description"]

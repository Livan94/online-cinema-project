from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute, iter_route_contexts

from src.dependencies import GROUP_RANK, RequireRole, get_current_user, get_optional_user

API_DESCRIPTION = (
    "Online cinema backend: catalog, cart, orders and Stripe payments.\n\n"
    "Get an access token with `POST /api/v1/auth/login`, then click **Authorize**. "
    "Roles: USER < MODERATOR < ADMIN."
)

OPENAPI_TAGS = [
    {"name": "accounts", "description": "Registration and account activation."},
    {"name": "auth", "description": "Login, logout, tokens and passwords."},
    {"name": "movies", "description": "Movie catalog and moderator management."},
    {"name": "genres", "description": "Genres and movie counts per genre."},
    {"name": "stars", "description": "Actors."},
    {"name": "directors", "description": "Directors."},
    {"name": "certifications", "description": "Age ratings."},
    {"name": "reactions and ratings", "description": "Likes, dislikes and 1-10 ratings."},
    {"name": "comments", "description": "Comments, replies and comment likes."},
    {"name": "favorites", "description": "Favorite movies."},
    {"name": "notifications", "description": "Reply and like notifications."},
    {"name": "cart", "description": "Shopping cart."},
    {"name": "orders", "description": "Orders, refunds and purchased movies."},
    {"name": "payments", "description": "Payment history and the Stripe webhook."},
    {"name": "admin", "description": "Moderator and admin tools."},
    {"name": "system", "description": "Health checks."},
]


def _walk(dependant: Any):
    yield dependant
    for child in dependant.dependencies:
        yield from _walk(child)


def _error_responses(dependant: Any) -> dict[str, dict[str, str]]:
    calls = [node.call for node in _walk(dependant)]
    responses: dict[str, dict[str, str]] = {}
    if get_current_user in calls:
        responses["401"] = {"description": "Missing, invalid or expired access token"}
    elif get_optional_user in calls:
        responses["401"] = {
            "description": "Invalid or expired access token (the token is optional)"
        }
    roles = [call.minimum for call in calls if isinstance(call, RequireRole)]
    if roles:
        top = max(roles, key=GROUP_RANK.__getitem__)
        responses["403"] = {
            "description": f"Insufficient permissions ({top.name.lower()} role or higher required)"
        }
    return responses


def build_openapi(app: FastAPI) -> dict[str, Any]:
    if app.openapi_schema is None:
        schema = get_openapi(
            title=app.title,
            version=app.version,
            openapi_version=app.openapi_version,
            description=app.description,
            routes=app.routes,
            tags=app.openapi_tags,
        )
        for context in iter_route_contexts(app.routes):
            route = context.original_route
            if (
                not isinstance(route, APIRoute)
                or not route.include_in_schema
                or not context.methods
                or context.path_format is None
            ):
                continue
            extra = _error_responses(getattr(context, "dependant", None) or route.dependant)
            for method in context.methods:
                operation = schema["paths"].get(context.path_format, {}).get(method.lower())
                if operation is None:
                    continue
                merged = {**extra, **operation["responses"]}
                operation["responses"] = dict(sorted(merged.items()))
        app.openapi_schema = schema
    return app.openapi_schema

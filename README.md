# Online Cinema API

Backend for an online cinema built with FastAPI.

## Status
In development. Detailed description, setup instructions, and API documentation will be added gradually.

## Tech Stack
FastAPI, PostgreSQL, SQLAlchemy, Alembic, Redis, Celery, Docker Compose, Poetry, pytest.

## Getting Started
```bash
cp .env.example .env
docker compose up --build
```
API: http://localhost:8000, Swagger: http://localhost:8000/docs

## Migrations
```bash
docker compose exec web alembic upgrade head
docker compose exec web alembic revision --autogenerate -m "message"
```

## Testing
```bash
docker compose exec web pytest --cov=src
```
Emails in development are caught by Mailpit: http://localhost:8025

## Authentication
- Login returns a JWT pair. Send `Authorization: Bearer <access_token>`.
- Roles: USER < MODERATOR < ADMIN (higher roles inherit lower permissions).

Create the first admin:
```bash
docker compose exec web python -m src.scripts.create_admin admin@example.com
```

## Background tasks
Celery worker sends emails; celery-beat removes expired tokens every hour.
```bash
docker compose logs -f celery_worker celery_beat
```

## Movies API
| Method | Path | Access |
|--------|------|--------|
| GET | `/api/v1/movies/{id}` | public |
| POST / PATCH / DELETE | `/api/v1/movies[/{id}]` | moderator+ |
| GET | `/api/v1/{genres,stars,directors,certifications}` | public |
| POST / PUT / DELETE | `/api/v1/{genres,stars,directors,certifications}[/{id}]` | moderator+ |
| GET | `/api/v1/genres/with-counts` | public (genres with movie counts) |


### Catalog query
`GET /api/v1/movies` (public) supports:
- `page`, `page_size` (max 100)
- `q` (title, description, actor, director)
- `year`, `year_from`, `year_to`, `imdb_min`, `imdb_max`, `price_min`, `price_max`
- `genre_id`, `director_id`, `star_id`, `certification_id`
- `sort_by` (`id|name|year|imdb|price|votes`), `order` (`asc|desc`)

Example: `/api/v1/movies?q=nolan&sort_by=votes&order=desc&page=1&page_size=10`


### Reactions, ratings and comments
| Method | Path | Access |
|--------|------|--------|
| GET | `/api/v1/movies/{id}/reaction`, `/rating` | public (adds `my_*` when authorized) |
| PUT / DELETE | `/api/v1/movies/{id}/reaction` (`like`/`dislike`), `/rating` (1-10) | authenticated |
| GET | `/api/v1/movies/{id}/comments` | public, paginated, replies nested |
| POST | `/api/v1/movies/{id}/comments` (`parent_id` for a reply) | authenticated |
| DELETE | `/api/v1/comments/{id}` | author or moderator+ |


### Favorites (authenticated)
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/favorites` | My favorites; same pagination, filters, search and sorting as `GET /movies` |
| PUT | `/api/v1/favorites/{movie_id}` | Add a movie (idempotent) |
| DELETE | `/api/v1/favorites/{movie_id}` | Remove a movie (idempotent) |


### Comment likes and notifications (authenticated)
| Method | Path | Description |
|--------|------|-------------|
| PUT / DELETE | `/api/v1/comments/{id}/like` | Like / unlike a comment (idempotent) |
| GET | `/api/v1/notifications` | My notifications (`reply`, `comment_like`); `unread_only`, pagination |
| POST | `/api/v1/notifications/{id}/read` | Mark one as read |
| POST | `/api/v1/notifications/read-all` | Mark all as read |

Replies also trigger an email to the parent comment author. Comment lists include `likes_count` and `liked_by_me`.


### Cart (authenticated)
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/cart` | My cart with title, price, genres, year and total |
| POST | `/api/v1/cart/items` | Add a movie (`{"movie_id": 1}`); 409 if already in the cart |
| DELETE | `/api/v1/cart/items/{movie_id}` | Remove a movie |
| DELETE | `/api/v1/cart` | Clear the cart |
| GET | `/api/v1/admin/carts/{user_id}` | View a user's cart (moderator+) |

`DELETE /api/v1/movies/{id}` returns 409 when the movie is in carts; use `?force=true` to delete anyway.


### Orders (authenticated)
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/orders` | Place a `pending` order from the cart (purchased movies are excluded) |
| GET | `/api/v1/orders` | My orders (date, movies, total, status); `status` filter, pagination |
| GET | `/api/v1/orders/{id}` | One of my orders |
| POST | `/api/v1/orders/{id}/cancel` | Cancel an unpaid order (paid ones need a refund) |
| GET | `/api/v1/purchases` | My purchased movies (catalog filters, search, sorting) |
| GET | `/api/v1/admin/orders` | All orders (moderator+): `user_id`, `status`, `created_from`, `created_to` |


## Payments (Stripe sandbox)
1. Get sandbox keys (never use live keys here) and set in `.env`:
   `STRIPE_SECRET_KEY=sk_test_...`, `STRIPE_CURRENCY=usd`
2. `POST /api/v1/orders/{id}/pay` returns `checkout_url`; open it and pay with the test card `4242 4242 4242 4242`.
3. Tests use a fake gateway and need no Stripe keys.


### Webhooks (local)
1. `stripe listen --forward-to localhost:8000/api/v1/payments/webhook`
2. Put the printed `whsec_...` into `.env` as `STRIPE_WEBHOOK_SECRET` and restart the app.
3. After a successful test payment the order becomes `paid`, the cart is cleaned and a confirmation email is sent.


### Payment history and refunds
- `GET /api/v1/payments` — my payments (filters: `status`; pagination).
- `GET /api/v1/admin/payments` — all payments for moderators (`user_id`, `status`, `created_from`, `created_to`).
- `POST /api/v1/orders/{id}/refund` — full refund of a paid order via Stripe; the order becomes `canceled` and the movies can be bought again.
- Subscribe the Stripe webhook to `checkout.session.completed`, `checkout.session.expired` and `charge.refunded`.


## API documentation
`/docs` (Swagger UI), `/redoc` and `/openapi.json` are available to authenticated users only (any role).
Open them in a browser and sign in with your account email and password (HTTP Basic),
or send `Authorization: Bearer <access token>`. Use HTTPS in production.


![CI](https://github.com/Livan94/online-cinema-project/actions/workflows/ci.yml/badge.svg)

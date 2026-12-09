# Online Cinema API

[![CI](https://github.com/Livan94/online-cinema-project/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/Livan94/online-cinema-project/actions/workflows/ci.yml)

Backend for an online cinema built with FastAPI: movie catalog, comments and ratings, favorites, shopping cart, orders and Stripe payments.

## Live Demo

**Swagger UI: https://www.cinema-project.online/docs**  
**ReDoc: https://www.cinema-project.online/redoc**

The documentation is protected with HTTP Basic Auth: the browser asks for a login, enter an account email and its password. Then use `POST /api/v1/auth/login` to get an access token and click **Authorize** to call protected endpoints.

| Role | Email | Password |
|------|-------|----------|
| Admin | `admin@example.com` | `Admin1234!` |
| Moderator | `moderator@example.com` | `Moder1234!` |
| User | `user1@example.com` | `User1234!` |

Notes for testing:
- **Payments** run in the Stripe sandbox. Pay with the test card `4242 4242 4242 4242`, any future expiry date and any CVC.
- **Refunds** work only for orders paid through the sandbox checkout. Seeded demo orders have fake payment ids, so refunding them returns `502`.
- **Registration:** activation emails are not delivered on the demo server. After registering, ask an admin to activate the account via `POST /api/v1/admin/users/{id}/activate`, or use the demo accounts above.

## Features

- Registration with email activation, JWT access/refresh tokens, logout, password change and reset
- Roles: `USER` < `MODERATOR` < `ADMIN` (higher roles inherit lower permissions)
- Movie catalog with pagination, filters, search and sorting; genres, stars, directors and certifications
- Likes/dislikes, 1-10 ratings, comments with replies and comment likes
- Notifications for replies and likes (in-app and by email)
- Favorites and purchased movies with the same catalog filters
- Shopping cart and orders
- Stripe Checkout payments, webhooks, payment history and refunds
- Background jobs with Celery: emails and hourly cleanup of expired tokens
- Protected OpenAPI documentation (Swagger UI, ReDoc)
- CI/CD with GitHub Actions and automatic deployment

## Technology Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy (async), Alembic, Pydantic
- **Data:** PostgreSQL, Redis
- **Background tasks:** Celery (worker + beat)
- **Payments:** Stripe (sandbox)
- **Infrastructure:** Docker, Docker Compose, Caddy (HTTPS), GitHub Actions
- **Tooling:** Poetry, pytest, black, flake8, mypy
- **Development email:** Mailpit

## Getting Started with Docker

Requirements: Docker with Docker Compose and Git.

1. Clone the repository:
   ```bash
   git clone https://github.com/Livan94/online-cinema-project.git
   cd online-cinema-project
   ```

2. Create the environment file and edit it:
   ```bash
   cp .env.example .env
   ```
   Set at least `POSTGRES_PASSWORD` and `SECRET_KEY` (generate one with `openssl rand -hex 32`). The Stripe variables are optional: without them, the payment endpoints return `503`.

   | Variable | Description |
   |----------|-------------|
   | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Database credentials |
   | `SECRET_KEY` | Secret for signing JWT tokens |
   | `APP_BASE_URL` | Public base URL (used in Stripe redirects) |
   | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_CURRENCY` | Stripe sandbox settings |

3. Build and start all services (web, PostgreSQL, Redis, Celery worker and beat, Mailpit):
   ```bash
   docker compose up --build
   ```

4. In another terminal, apply the migrations:
   ```bash
   docker compose exec web alembic upgrade head
   ```

5. Load the test data (see below).

Available locally:
- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- Mailpit (development emails): http://localhost:8025

Create a new migration after changing the models:
```bash
docker compose exec web alembic revision --autogenerate -m "message"
```

### Seed data

`data/seed_test.json` contains demo users, movies, carts and orders. Load it after the migrations:

```bash
docker compose exec web python -m src.scripts.seed_test_db data/seed_test.json
```

The command creates the user groups and is safe to run again: existing users and movies are skipped. The demo accounts are the ones listed in [Live Demo](#live-demo).

To create your own admin instead:
```bash
docker compose exec web python -m src.scripts.create_admin admin@example.com
```

### Running tests

```bash
docker compose exec web pytest --cov=src
```

The suite has 382 tests with about 94% coverage (CI requires at least 90%). Tests use a fake payment gateway and do not need Stripe keys.

### Logs

```bash
docker compose logs -f web celery_worker celery_beat
```

## API Documentation

`/docs` (Swagger UI), `/redoc` and `/openapi.json` are available to authenticated users only (any role). Sign in with your account email and password (HTTP Basic) or send `Authorization: Bearer <access_token>`.

### Authentication

Login returns a JWT pair. Send `Authorization: Bearer <access_token>` and use the refresh token to get a new access token.

### Movies

| Method | Path | Access |
|--------|------|--------|
| GET | `/api/v1/movies`, `/api/v1/movies/{id}` | public |
| POST / PATCH / DELETE | `/api/v1/movies[/{id}]` | moderator+ |
| GET | `/api/v1/{genres,stars,directors,certifications}` | public |
| POST / PUT / DELETE | `/api/v1/{genres,stars,directors,certifications}[/{id}]` | moderator+ |
| GET | `/api/v1/genres/with-counts` | public (genres with movie counts) |

`GET /api/v1/movies` supports:
- `page`, `page_size` (max 100)
- `q` (title, description, actor, director)
- `year`, `year_from`, `year_to`, `imdb_min`, `imdb_max`, `price_min`, `price_max`
- `genre_id`, `director_id`, `star_id`, `certification_id`
- `sort_by` (`id|name|year|imdb|price|votes`), `order` (`asc|desc`)

Example: `/api/v1/movies?q=nolan&sort_by=votes&order=desc&page=1&page_size=10`

`DELETE /api/v1/movies/{id}` returns 409 when the movie is in carts; use `?force=true` to delete anyway.

### Reactions, ratings and comments

| Method | Path | Access |
|--------|------|--------|
| GET | `/api/v1/movies/{id}/reaction`, `/rating` | public (adds `my_*` when authorized) |
| PUT / DELETE | `/api/v1/movies/{id}/reaction` (`like`/`dislike`), `/rating` (1-10) | authenticated |
| GET | `/api/v1/movies/{id}/comments` | public, paginated, replies nested |
| POST | `/api/v1/movies/{id}/comments` (`parent_id` only for a reply) | authenticated |
| PUT / DELETE | `/api/v1/comments/{id}/like` | authenticated |
| DELETE | `/api/v1/comments/{id}` | author or moderator+ |

### Favorites and notifications (authenticated)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/favorites` | My favorites; same pagination, filters, search and sorting as `GET /movies` |
| PUT / DELETE | `/api/v1/favorites/{movie_id}` | Add / remove a movie (idempotent) |
| GET | `/api/v1/notifications` | My notifications (`reply`, `comment_like`); `unread_only`, pagination |
| POST | `/api/v1/notifications/{id}/read` | Mark one as read |
| POST | `/api/v1/notifications/read-all` | Mark all as read |

Replies also trigger an email to the parent comment author.

### Cart and orders (authenticated)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/cart` | My cart with title, price, genres, year and total |
| POST | `/api/v1/cart/items` | Add a movie (`{"movie_id": 1}`); 409 if already in the cart |
| DELETE | `/api/v1/cart/items/{movie_id}` | Remove a movie |
| DELETE | `/api/v1/cart` | Clear the cart |
| POST | `/api/v1/orders` | Place a `pending` order from the cart (purchased movies are excluded) |
| GET | `/api/v1/orders`, `/api/v1/orders/{id}` | My orders; `status` filter, pagination |
| POST | `/api/v1/orders/{id}/cancel` | Cancel an unpaid order (paid ones need a refund) |
| GET | `/api/v1/purchases` | My purchased movies (catalog filters, search, sorting) |
| GET | `/api/v1/admin/carts/{user_id}` | View a user's cart (moderator+) |
| GET | `/api/v1/admin/orders` | All orders (moderator+): `user_id`, `status`, `created_from`, `created_to` |

### Payments

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/orders/{id}/pay` | Create a Stripe Checkout session, returns `checkout_url` |
| POST | `/api/v1/payments/webhook` | Stripe webhook receiver (signature verified) |
| GET | `/api/v1/payments` | My payments; `status` filter, pagination |
| POST | `/api/v1/orders/{id}/refund` | Full refund of a paid order |
| GET | `/api/v1/admin/payments` | All payments (moderator+): `user_id`, `status`, `created_from`, `created_to` |

## Stripe Sandbox Setup

Use sandbox keys only, never live keys.

1. Set `STRIPE_SECRET_KEY=sk_test_...` and `STRIPE_CURRENCY=usd` in `.env`.
2. Forward webhooks to your local app:
   ```bash
   stripe listen --forward-to localhost:8000/api/v1/payments/webhook
   ```
   Put the printed `whsec_...` into `.env` as `STRIPE_WEBHOOK_SECRET` and restart the app.
3. Call `POST /api/v1/orders/{id}/pay`, open `checkout_url` and pay with the test card `4242 4242 4242 4242`.

After a successful payment the order becomes `paid`, the cart is cleaned and a confirmation email is sent. A full refund makes the order `canceled` and the movies can be bought again.

On a server, create a webhook endpoint in the Stripe Dashboard pointing to `https://<your-domain>/api/v1/payments/webhook` and subscribe it to `checkout.session.completed`, `checkout.session.expired` and `charge.refunded`. Use its own signing secret.

## CI/CD

GitHub Actions (`.github/workflows/ci.yml`) runs checks on every push and PR, with automatic image builds and deployment triggered on pushes to `develop`:

1. **Lint:** black and flake8
2. **Type check:** mypy
3. **Tests and coverage:** pytest with a minimum of 90% coverage
4. **Build and push:** Docker image to GHCR
5. **Deploy:** over SSH to the server running Docker Compose with Caddy for automatic HTTPS (only after all previous jobs pass)

Required repository secrets: `SSH_HOST`, `SSH_USER`, `SSH_PRIVATE_KEY`, `SSH_KNOWN_HOSTS`.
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
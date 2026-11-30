# Online Cinema API

Backend для онлайн-кінотеатру на FastAPI.

## Статус
У розробці. Детальний опис, інструкція запуску та документація API будуть додані поступово.

## Стек
FastAPI, PostgreSQL, SQLAlchemy, Alembic, Redis, Celery, Docker Compose, Poetry, pytest.

## Запуск
```bash
cp .env.example .env
docker compose up --build
```
API: http://localhost:8000, Swagger: http://localhost:8000/docs

## Міграції
```bash
docker compose exec web alembic upgrade head
docker compose exec web alembic revision --autogenerate -m "message"
```
# URL Shortener на FastAPI и Redis

[![CI](https://github.com/sacha45454-png/redis-url-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/sacha45454-png/redis-url-shortener/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688)
![Redis](https://img.shields.io/badge/Redis-7-DC382D)
![Docker Compose](https://img.shields.io/badge/Docker%20Compose-ready-2496ED)

Асинхронный сервис сокращения ссылок: принимает HTTP/HTTPS-URL, генерирует короткий код, хранит соответствие в Redis под ключом `link:{code}` и перенаправляет по короткой ссылке.

## Возможности

- `POST /links` — создать короткую ссылку (`201 Created`). Код детерминированный: первые 6 hex-символов SHA-256 от URL; при коллизии перебираются суффиксы `-1`, `-2`, … до 10 попыток. Повторный запрос для того же URL возвращает тот же код.
- `GET /links/{code}` — получить исходный URL по коду (`200 OK` / `404`).
- `GET /{code}` — редирект `307 Temporary Redirect` на исходный URL (`404`, если кода нет).
- Валидация URL через Pydantic `HttpUrl` — невалидный адрес возвращает `422`.
- Атомарная запись в Redis через `SET ... NX` (`set_if_absent`), ошибки Redis и исчерпание попыток — `503`.
- Один асинхронный Redis-клиент на процесс приложения, создаётся и закрывается в `lifespan`.

## Архитектура

```text
HTTP → FastAPI (app.py) → LinkRepository (repository.py) → RedisClient (redis_client.py) → Redis
```

| Модуль | Ответственность |
|---|---|
| `url_shortener/app.py` | HTTP-маршруты, `lifespan`, преобразование ошибок в HTTP-статусы |
| `url_shortener/repository.py` | генерация кода, разрешение коллизий, чтение и запись ссылок |
| `url_shortener/redis_client.py` | обёртка над `redis.asyncio`: `get`, `set_if_absent`, `close` |
| `url_shortener/schemas.py` | Pydantic-схемы `LinkCreate`, `LinkCreated`, `LinkInfo` |

## Стек

Python 3.11 · FastAPI · Pydantic · redis-py (asyncio) · Uvicorn · uv · pytest · Docker Compose · GitHub Actions

## Быстрый старт

Нужны Git, Docker и Docker Compose v2:

```bash
git clone https://github.com/sacha45454-png/redis-url-shortener.git
cd redis-url-shortener
docker compose up --build -d
```

Приложение: <http://localhost:8080>, Swagger UI: <http://localhost:8080/docs>.

```bash
# Создать ссылку
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.org/"}'
# HTTP/1.1 201 Created
# {"code":"8198d1","short_url":"http://localhost:8080/8198d1"}

# Найти ссылку по коду
curl -s http://localhost:8080/links/8198d1
# {"code":"8198d1","url":"https://example.org/"}

# Перейти по короткой ссылке
curl -i http://localhost:8080/8198d1
# HTTP/1.1 307 Temporary Redirect
# location: https://example.org/
```

Проверить запись в Redis: `docker compose exec redis redis-cli GET link:8198d1`. Остановить стенд: `docker compose down`.

## API

| Метод | Путь | Ответ | Описание |
|---|---|---|---|
| `POST` | `/links` | `201` `{"code", "short_url"}` | создать короткую ссылку |
| `GET` | `/links/{code}` | `200` `{"code", "url"}` или `404` | получить исходный URL |
| `GET` | `/{code}` | `307` + `Location` или `404` | редирект |
| `GET` | `/docs` | Swagger UI | интерактивная документация |

Ошибки: `422` — невалидный URL, `503` — Redis недоступен или не удалось подобрать свободный код.

## Переменные окружения

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `REDIS_URL` | URL подключения к Redis | `redis://localhost:6379/0` |
| `BASE_URL` | Базовый адрес для формирования `short_url` | `http://localhost:8080` |

## Локальный запуск и тесты

```bash
uv python install 3.11
uv sync --locked
uv run uvicorn url_shortener.app:app --reload --port 8080
```

Для тестов нужен отдельный Redis на `localhost:6380` (база 15) — именно с ним работает `pytest`; в CI Redis поднимается автоматически:

```bash
uv run pytest -q
```

## Материалы

- [Полный отчёт с примерами, логами и скриншотами](docs/REPORT.md)
- [Логи запусков](docs/logs)
- [Скриншоты](docs/screenshots)

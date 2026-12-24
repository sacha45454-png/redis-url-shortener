# Сервис сокращения ссылок на FastAPI и Redis

**Автор:** Кожевников Александр Николаевич, GitHub: [sacha45454-png](https://github.com/sacha45454-png)  
**Дисциплина:** «Программирование», 5 семестр (ПРОГ-5)  

[![CI](https://github.com/sacha45454-png/redis-url-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/sacha45454-png/redis-url-shortener/actions/workflows/ci.yml)

Лабораторная работа 4 «Создание кластера с Redis с использованием Python» (ПРОГ-5).
Асинхронный HTTP-сервис на FastAPI, который сохраняет в Redis соответствие «короткий код → исходный URL» и перенаправляет пользователя по короткой ссылке.

В репозитории есть всё необходимое для проверки: исходный код, `pyproject.toml` и `uv.lock`, тесты `pytest`, `Dockerfile`, `compose.yaml`, этот отчёт и логи реальных запусков в каталоге [`docs/`](docs).

## Содержание

- [Что реализовано](#что-реализовано)
- [Структура репозитория](#структура-репозитория)
- [Быстрый старт: Docker Compose](#быстрый-старт-docker-compose)
- [Локальный запуск без Docker](#локальный-запуск-без-docker)
- [Переменные окружения](#переменные-окружения)
- [API](#api)
- [Как устроено решение](#как-устроено-решение)
- [Проверка шага 4: чтение и запись в Redis](#проверка-шага-4-чтение-и-запись-в-redis)
- [Тесты pytest](#тесты-pytest)
- [Результаты проверки API](#результаты-проверки-api)
- [Сценарий коллизии: как повторить](#сценарий-коллизии-как-повторить)
- [Docker Compose и Dockerfile](#docker-compose-и-dockerfile)
- [CI: GitHub Actions](#ci-github-actions)
- [Среда выполнения](#среда-выполнения)
- [Соответствие критериям оценивания](#соответствие-критериям-оценивания)

## Что реализовано

- `POST /links` — создаёт короткую ссылку для абсолютного HTTP/HTTPS-адреса и возвращает `201 Created` с полями `code` и `short_url`.
- `GET /links/{code}` — возвращает `200 OK` с полями `code` и `url` либо `404`.
- `GET /{code}` — перенаправляет на исходный URL ответом `307 Temporary Redirect` с заголовком `Location` либо возвращает `404`.
- Валидация входа через Pydantic (`HttpUrl`): некорректный URL или отсутствие поля `url` дают `422`.
- Хранение в Redis под ключом `link:{code}`; запись только через атомарную операцию `SET ... NX` (`set_if_absent`), поэтому существующие ссылки не перезаписываются.
- Короткий код — первые 6 шестнадцатеричных символов SHA-256 от UTF-8 представления URL; при коллизии добавляются суффиксы `-1`, `-2`, …; после 10 неудачных попыток возвращается `503`.
- Один асинхронный Redis-клиент на процесс приложения, создаётся в `lifespan` при старте FastAPI и закрывается при остановке.
- Зависимости зафиксированы через `uv` (`pyproject.toml`, `uv.lock`, `.python-version` = `3.11`).
- Стенд из двух сервисов (`app` и `redis`) в `compose.yaml` с проверкой готовности Redis и запуском приложения после неё.
- Тесты `pytest` на все шесть сценариев задания плюс проверка `503` и доступности `/docs` и `/openapi.json`.

## Структура репозитория

```text
.
├── .dockerignore
├── .gitattributes
├── .github/workflows/ci.yml      # CI: тесты и дымовой тест Docker Compose
├── .gitignore
├── .python-version               # 3.11
├── Dockerfile                    # образ приложения на python:3.11-slim-bookworm + uv
├── compose.yaml                  # сервисы app и redis, healthcheck Redis
├── pyproject.toml                # зависимости проекта и настройки pytest
├── uv.lock                       # зафиксированные версии зависимостей
├── README.md                     # этот отчёт
├── url_shortener/
│   ├── __init__.py
│   ├── app.py                    # FastAPI-приложение, lifespan, маршруты
│   ├── redis_client.py           # асинхронная обёртка RedisClient (get, set_if_absent, close)
│   ├── repository.py             # LinkRepository: коды, коллизии, лимит попыток
│   └── schemas.py                # Pydantic-модели LinkCreate, LinkCreated, LinkInfo
├── scripts/
│   ├── __init__.py
│   └── check_redis_client.py     # проверка шага 4 (set_if_absent / get)
├── tests/
│   └── test_links.py             # тесты pytest (Redis на localhost:6380, база 15)
└── docs/
    ├── logs/                     # реальные логи запусков и проверок
    └── screenshots/              # скриншоты Swagger UI и ответа API
```

## Быстрый старт: Docker Compose

Требуются Git, Docker и Docker Compose v2. Команды выполняются из корня репозитория.

```bash
git clone https://github.com/sacha45454-png/redis-url-shortener.git
cd redis-url-shortener

docker compose up --build -d     # сборка образа и запуск app + redis
docker compose ps
```

Приложение будет доступно по адресу <http://localhost:8080>, документация Swagger UI — <http://localhost:8080/docs>.

Проверка по шагам 6 и 8 задания:

```bash
# 1. Создать ссылку
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.org/"}'
# HTTP/1.1 201 Created
# {"code":"8198d1","short_url":"http://localhost:8080/8198d1"}

# 2. Убедиться, что запись лежит в Redis под ключом link:КОД
docker compose exec redis redis-cli GET link:8198d1
# https://example.org/

# 3. Найти ссылку через API
curl -s http://localhost:8080/links/8198d1
# {"code":"8198d1","url":"https://example.org/"}

# 4. Перейти по короткой ссылке (без следования редиректу)
curl -i http://localhost:8080/8198d1
# HTTP/1.1 307 Temporary Redirect
# location: https://example.org/

# 5. Перезапустить только приложение (Redis продолжает работать)
docker compose restart app
sleep 2

# 6. Ссылка по-прежнему работает
curl -s http://localhost:8080/links/8198d1
# {"code":"8198d1","url":"https://example.org/"}
curl -i http://localhost:8080/8198d1
# HTTP/1.1 307 Temporary Redirect
# location: https://example.org/
```

Остановить стенд:

```bash
docker compose down
```

> Код `8198d1` детерминирован: `sha256("https://example.org/")[:6] = "8198d1"`.
> Если запускать команды повторно на том же стенде, сервис вернёт тот же код.

## Локальный запуск без Docker

Для запуска нужны [uv](https://docs.astral.sh/uv/getting-started/installation/) и Redis, доступный на `localhost:6379` (подойдёт `redis:7-alpine` в Docker или локально установленный сервер Redis).

```bash
# 1. Установить Python 3.11 (указан в .python-version) и синхронизировать окружение
uv python install 3.11
uv sync --locked

# 2. Запустить Redis (если он ещё не запущен)
docker run --rm -d --name shortener-redis -p 127.0.0.1:6379:6379 redis:7-alpine
docker exec shortener-redis redis-cli PING    # PONG

# 3. Запустить приложение из корня проекта
uv run uvicorn url_shortener.app:app --reload --port 8080
```

После запуска открываются:

- <http://localhost:8080/docs> — Swagger UI;
- <http://localhost:8080/openapi.json> — схема OpenAPI.

Остановить локальный Redis: `docker stop shortener-redis`.

В Windows (PowerShell) те же команды `uv` работают без изменений; переменные окружения при необходимости задаются так:

```powershell
$env:REDIS_URL = "redis://localhost:6379/0"
$env:BASE_URL  = "http://localhost:8080"
uv run uvicorn url_shortener.app:app --port 8080
```

## Переменные окружения

| Переменная | Назначение | Значение по умолчанию |
|---|---|---|
| `REDIS_URL` | URL подключения к Redis; читается в `lifespan` при старте приложения | `redis://localhost:6379/0` |
| `BASE_URL` | Базовый адрес, из которого формируется `short_url` (`{BASE_URL}/{code}`) | `http://localhost:8080` |

В `compose.yaml` приложению передаются:

```yaml
environment:
  REDIS_URL: redis://redis:6379/0
  BASE_URL: http://localhost:8080
```

При локальном запуске без переменных используются значения по умолчанию, подходящие для Redis на `localhost:6379` и приложения на `localhost:8080`. Если порт 6379 занят, укажите другой, например:

```bash
REDIS_URL=redis://localhost:6380/0 uv run uvicorn url_shortener.app:app --port 8080
```

## API

### `POST /links`

Запрос: `Content-Type: application/json`, тело — модель `LinkCreate`:

```json
{"url": "https://example.org/"}
```

Ответ `201 Created` — модель `LinkCreated`:

```json
{"code": "8198d1", "short_url": "http://localhost:8080/8198d1"}
```

Ошибки:

- `422 Unprocessable Entity` — отсутствует поле `url` или значение не является абсолютным HTTP/HTTPS-адресом (например, `{"url": "example"}`);
- `503 Service Unavailable` — не удалось подобрать свободный код за 10 попыток (все кандидаты `base`, `base-1`, …, `base-9` заняты другими URL).

Перед сохранением `HttpUrl` приводится к строке (`str(payload.url)`), поэтому адрес может нормализоваться, например `https://example.org` → `https://example.org/`.

### `GET /links/{code}`

Ответ `200 OK` — модель `LinkInfo`:

```json
{"code": "8198d1", "url": "https://example.org/"}
```

Для неизвестного кода — `404 Not Found`:

```json
{"detail": "Link not found"}
```

### `GET /{code}`

Ответ `307 Temporary Redirect` с заголовком `Location: <исходный URL>`:

```http
HTTP/1.1 307 Temporary Redirect
location: https://example.org/
```

Для неизвестного кода — `404 Not Found`. Маршрут `/{code}` объявлен в `app.py` после `/links` и `/links/{code}`, поэтому не перехватывает их; `/docs` и `/openapi.json` продолжают открываться.

### Примеры запросов

```bash
# Создание ссылки
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.org/"}'

# Поиск по коду
curl -i http://localhost:8080/links/8198d1

# Переход по короткой ссылке
curl -i http://localhost:8080/8198d1

# Неизвестный код в обоих маршрутах чтения
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/links/unknown   # 404
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/unknown         # 404

# Невалидный URL
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"example"}'
# HTTP/1.1 422 Unprocessable Entity
# {"detail":[{"type":"url_parsing","loc":["body","url"],"msg":"Input should be a valid URL, relative URL without a base","input":"example","ctx":{"error":"relative URL without a base"}}]}
```

## Как устроено решение

| Файл | Ответственность |
|---|---|
| `url_shortener/schemas.py` | `LinkCreate(url: HttpUrl)`, `LinkCreated(code, short_url)`, `LinkInfo(code, url)`. |
| `url_shortener/redis_client.py` | `RedisClient`: обёртка над `redis.asyncio.from_url(url, decode_responses=True)`. Методы `get(key)` → `str \| None`, `set_if_absent(key, value)` → `bool` (Redis `SET key value NX`), `close()` → `aclose()`. |
| `url_shortener/repository.py` | `base_code(url)` — первые 6 hex-символов SHA-256 от UTF-8 URL. `LinkRepository.create(url)` резервирует код через `set_if_absent`, проверяет совпадение URL при занятом ключе, перебирает суффиксы `-1`, `-2`, … до `MAX_CODE_ATTEMPTS = 10`, затем выбрасывает `CodeGenerationError`. `get_url(code)` читает `link:{code}`. |
| `url_shortener/app.py` | `lifespan` читает `REDIS_URL` и `BASE_URL`, один раз создаёт `RedisClient` и `LinkRepository`, закрывает клиент при остановке. Маршруты преобразуют результаты репозитория в HTTP-ответы; `CodeGenerationError` → `503`. |
| `scripts/check_redis_client.py` | Отдельная проверка шага 4: чтение, первая запись, повторная запись с тем же ключом. |

### Жизненный цикл Redis-клиента

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    redis_url = os.getenv("REDIS_URL", DEFAULT_REDIS_URL)
    redis_client = RedisClient(redis_url)
    app.state.redis = redis_client
    app.state.links = LinkRepository(redis_client)
    app.state.base_url = os.getenv("BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    try:
        yield
    finally:
        await redis_client.close()
```

Клиент создаётся один раз на процесс приложения при старте и переиспользует соединения `redis.asyncio`; при остановке закрывается через `aclose()`. Все операции чтения и записи выполняются через `await`.

### Выбор кода и разрешение коллизий

1. `base = sha256(url.encode("utf-8")).hexdigest()[:6]`.
2. Для кандидатов `base`, `base-1`, `base-2`, … (не более 10 попыток) выполняется `set_if_absent("link:{candidate}", url)` — одна атомарная команда `SET key value NX`, которая не перезаписывает существующий ключ.
3. Если запись удалась — возвращается кандидат. Если ключ уже занят и `get("link:{candidate}") == url` — возвращается уже существующий код (повторная отправка того же URL идемпотентна). Если ключ занят другим URL — перебирается следующий кандидат с суффиксом.
4. Если все 10 кандидатов заняты другими URL, репозиторий выбрасывает `CodeGenerationError`, а обработчик `POST /links` возвращает `503 Service Unavailable`.

## Проверка шага 4: чтение и запись в Redis

Скрипт `scripts/check_redis_client.py` использует именно `RedisClient` из приложения (то есть `get` и `set_if_absent` поверх `redis.asyncio`) и служебный ключ `check:set-if-absent`.

Запуск при поднятом Redis на `localhost:6379`:

```bash
uv run python -m scripts.check_redis_client
```

Реальный вывод (сохранён в [`docs/logs/redis-client-check.log`](docs/logs/redis-client-check.log)):

```text
get('check:set-if-absent') до записи -> None
set_if_absent('check:set-if-absent', 'first-value') -> True
get('check:set-if-absent') после первой записи -> 'first-value'
set_if_absent('check:set-if-absent', 'second-value') -> False
get('check:set-if-absent') после повторной попытки -> 'first-value'
Проверка пройдена: повторная запись отклонена, исходное значение сохранено.
```

Повторная запись вернула `False` (команда `SET NX` не перезаписала ключ), а чтение вернуло исходное значение `first-value`.

## Тесты pytest

Тесты находятся в [`tests/test_links.py`](tests/test_links.py). Для них нужен отдельный Redis на `localhost:6380`; используется только база 15 (`redis://localhost:6380/15`). Перед каждым тестом база очищается через синхронный `redis.Redis` (`flushdb()`), после проверки вспомогательный клиент закрывается. Приложение при этом работает через `redis.asyncio`, а `TestClient(app, follow_redirects=False)` запускает `lifespan` и позволяет проверить сам ответ `307`. Переменные `REDIS_URL` и `BASE_URL` задаются через `monkeypatch.setenv` до входа в `TestClient`.

Запуск (команды из задания):

```bash
docker run --rm -d --name shortener-test-redis -p 127.0.0.1:6380:6379 redis:7-alpine
docker exec shortener-test-redis redis-cli PING      # PONG
uv run --locked pytest -q
docker stop shortener-test-redis
```

Результат прогона (файл [`docs/logs/pytest.log`](docs/logs/pytest.log)):

```text
.........                                                                [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  S:\45\redis-url-shortener\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
9 passed, 1 warning in 0.65s
```

Предупреждение относится к самой зависимости `fastapi.testclient`/`starlette` (в задании для тестов указан `httpx`) и на результаты не влияет.

Соответствие сценариев задания тестам:

| Сценарий задания | Тест | Результат |
|---|---|---|
| Создание и поиск | `test_create_and_lookup` | passed |
| Перенаправление | `test_redirect` | passed |
| Невалидный ввод (нет поля `url`; `{"url":"example"}`) | `test_invalid_input[payload0]`, `test_invalid_input[payload1]` | passed |
| Неизвестный код (оба маршрута) | `test_unknown_code` | passed |
| Повторный запрос | `test_repeated_url_returns_same_code` | passed |
| Коллизия | `test_collision_appends_suffix_and_keeps_existing` | passed |
| Исчерпание попыток → `503` (дополнительно) | `test_collision_exhaustion_returns_503` | passed |
| `/docs` и `/openapi.json` открываются (дополнительно) | `test_docs_and_openapi_available` | passed |

Каждый сценарий был также запущен отдельно — все 9 проходят ([`docs/logs/pytest-individual.log`](docs/logs/pytest-individual.log)):

```text
tests/test_links.py::test_create_and_lookup => 1 passed in 0.43s
tests/test_links.py::test_redirect => 1 passed in 0.43s
tests/test_links.py::test_invalid_input[payload0] => 1 passed in 0.42s
tests/test_links.py::test_invalid_input[payload1] => 1 passed in 0.41s
tests/test_links.py::test_unknown_code => 1 passed in 0.42s
tests/test_links.py::test_docs_and_openapi_available => 1 passed in 0.41s
tests/test_links.py::test_repeated_url_returns_same_code => 1 passed in 0.42s
tests/test_links.py::test_collision_appends_suffix_and_keeps_existing => 1 passed in 0.43s
tests/test_links.py::test_collision_exhaustion_returns_503 => 1 passed in 0.42s
```

Локально тесты запускались на Windows с нативным Redis 8.12.2 на порту 6380 (конфигурация `bind 127.0.0.1 ::1`), так как Docker в локальной среде недоступен; в CI используется `redis:7-alpine` (см. [CI](#ci-github-actions)).

## Результаты проверки API

Ниже приведены реальные ответы сервиса, запущенного локально на `http://127.0.0.1:8080` с Redis на `localhost:6379`. Полные протоколы: [`docs/logs/live-checks.log`](docs/logs/live-checks.log), логи uvicorn [`docs/logs/app.log`](docs/logs/app.log) и [`docs/logs/app-restart.log`](docs/logs/app-restart.log).

| Действие | Ожидаемый результат | Получено |
|---|---|---|
| `POST /links` с `{"url":"https://example.org/"}` | `201`, `code` и `short_url` | `201`, `{"code":"8198d1","short_url":"http://localhost:8080/8198d1"}` |
| `GET /links/8198d1` | `200`, исходный URL в JSON | `200`, `{"code":"8198d1","url":"https://example.org/"}` |
| `GET /8198d1` | `307`, `Location` — исходный URL | `307`, `location: https://example.org/` |
| `redis-cli GET link:8198d1` | исходный URL | `https://example.org/` |
| `GET /links/unknown`, `GET /unknown` | `404` | `404` в обоих случаях |
| `POST /links` с `{"url":"example"}` | `422` | `422`, `url_parsing` |
| Искусственная коллизия | новый код с суффиксом, старая запись жива | `fd2ac0-1`; `fd2ac0` → `https://other.example/` |
| Перезапуск приложения (`app`) | ссылка продолжает работать | после перезапуска `GET /links/8198d1` → `200`, `GET /8198d1` → `307` |

Фрагменты ответов:

```http
POST /links
HTTP/1.1 201 Created
content-type: application/json

{"code":"8198d1","short_url":"http://localhost:8080/8198d1"}
```

```http
GET /links/8198d1
HTTP/1.1 200 OK
content-type: application/json

{"code":"8198d1","url":"https://example.org/"}
```

```http
GET /8198d1
HTTP/1.1 307 Temporary Redirect
location: https://example.org/
```

```http
POST /links  {"url":"example"}
HTTP/1.1 422 Unprocessable Entity
content-type: application/json

{"detail":[{"type":"url_parsing","loc":["body","url"],"msg":"Input should be a valid URL, relative URL without a base","input":"example","ctx":{"error":"relative URL without a base"}}]}
```

После перезапуска приложения (новый процесс uvicorn, Redis не перезапускался) в [`docs/logs/app-restart.log`](docs/logs/app-restart.log):

```text
INFO:     Started server process [14636]
INFO:     Application startup complete.
INFO:     127.0.0.1:63190 - "GET /links/8198d1 HTTP/1.1" 200 OK
INFO:     127.0.0.1:63192 - "GET /8198d1 HTTP/1.1" 307 Temporary Redirect
```

### Скриншоты

Swagger UI со всеми тремя операциями (`docs/screenshots/swagger.png`):

![Swagger UI сервиса сокращения ссылок](docs/screenshots/swagger.png)

Ответ `GET /links/8198d1` в браузере (`docs/screenshots/link-lookup.png`):

![Ответ GET /links/8198d1](docs/screenshots/link-lookup.png)

## Сценарий коллизии: как повторить

Тестовый URL: `https://collision.example.org/`. Первые 6 hex-символов SHA-256 от его UTF-8 представления равны `fd2ac0`, то есть сервис сначала попытается занять ключ `link:fd2ac0`.

### Вариант 1: через Docker Compose (из корня репозитория)

```bash
# 1. Поднять чистый стенд
docker compose down
docker compose up --build -d

# 2. Вычислить базовый код для тестового URL
BASE=$(python3 -c 'import hashlib; print(hashlib.sha256(b"https://collision.example.org/").hexdigest()[:6])')
echo "$BASE"                       # fd2ac0
# На Linux также подойдёт: BASE=$(printf '%s' 'https://collision.example.org/' | sha256sum | cut -c1-6)

# 3. Занять базовый ключ другим URL
docker compose exec redis redis-cli SET "link:$BASE" "https://other.example/"
# OK

# 4. Отправить тестовый URL в сервис
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://collision.example.org/"}'
# HTTP/1.1 201 Created
# {"code":"fd2ac0-1","short_url":"http://localhost:8080/fd2ac0-1"}

# 5. Проверить новую ссылку и сохранность прежней записи
curl -s http://localhost:8080/links/fd2ac0-1
# {"code":"fd2ac0-1","url":"https://collision.example.org/"}
curl -s http://localhost:8080/links/fd2ac0
# {"code":"fd2ac0","url":"https://other.example/"}

docker compose exec redis redis-cli GET link:fd2ac0
# https://other.example/
docker compose exec redis redis-cli GET link:fd2ac0-1
# https://collision.example.org/

# 6. Убедиться, что перенаправления ведут по своим адресам
curl -i http://localhost:8080/fd2ac0     # 307, location: https://other.example/
curl -i http://localhost:8080/fd2ac0-1   # 307, location: https://collision.example.org/

# 7. Повторная отправка того же URL возвращает уже созданный код с суффиксом
curl -s -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://collision.example.org/"}'
# {"code":"fd2ac0-1","short_url":"http://localhost:8080/fd2ac0-1"}
```

### Вариант 2: без Docker (локальный Redis на `localhost:6379`)

Отличаются только команды работы с Redis — вместо `docker compose exec redis redis-cli ...` используется `redis-cli -h localhost -p 6379 ...`:

```bash
BASE=$(python3 -c 'import hashlib; print(hashlib.sha256(b"https://collision.example.org/").hexdigest()[:6])')
redis-cli -h localhost -p 6379 SET "link:$BASE" "https://other.example/"
curl -i -X POST http://localhost:8080/links \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://collision.example.org/"}'
redis-cli -h localhost -p 6379 GET "link:$BASE"
redis-cli -h localhost -p 6379 GET "link:$BASE-1"
```

Именно этот сценарий был выполнен локально; фрагмент реального протокола ([`docs/logs/live-checks.log`](docs/logs/live-checks.log)):

```text
# base code SHA-256 for https://collision.example.org/: fd2ac0

$ redis-cli -h localhost -p 6379 SET link:fd2ac0 https://other.example/
OK

$ curl -s -i -X POST http://127.0.0.1:8080/links -H Content-Type: application/json --data-binary @demo-collision.json
HTTP/1.1 201 Created
{"code":"fd2ac0-1","short_url":"http://localhost:8080/fd2ac0-1"}

$ curl -s http://127.0.0.1:8080/links/fd2ac0
{"code":"fd2ac0","url":"https://other.example/"}

$ curl -s http://127.0.0.1:8080/links/fd2ac0-1
{"code":"fd2ac0-1","url":"https://collision.example.org/"}

$ redis-cli -h localhost -p 6379 GET link:fd2ac0
https://other.example/

$ redis-cli -h localhost -p 6379 GET link:fd2ac0-1
https://collision.example.org/
```

(В реальном логе путь к `redis-cli.exe` на Windows указан полностью; в отчёте он сокращён.)

### Что проверяет сценарий

- Сервис не перезаписывает `link:fd2ac0`, занятый другим URL: возвращается `fd2ac0-1`.
- Прежняя запись `link:fd2ac0 → https://other.example/` и её редирект сохраняются.
- Новая запись `link:fd2ac0-1 → https://collision.example.org/` доступна через `GET /links/{code}` и `GET /{code}`.
- Повторная отправка того же URL возвращает уже существующий `fd2ac0-1` (проверка `get(key) == url` в репозитории).
- Если занять все 10 кандидатов (`fd2ac0`, `fd2ac0-1`, …, `fd2ac0-9`) другими URL, `POST /links` вернёт `503`; это автоматически проверяет `test_collision_exhaustion_returns_503`.

## Docker Compose и Dockerfile

### `Dockerfile`

```dockerfile
FROM python:3.11-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY url_shortener ./url_shortener

EXPOSE 8080

CMD [".venv/bin/uvicorn", "url_shortener.app:app", "--host", "0.0.0.0", "--port", "8080"]
```

- Базовый образ — `python:3.11-slim-bookworm`.
- Бинарник `uv` копируется из официального образа `ghcr.io/astral-sh/uv` с фиксированным тегом `0.14.0` (наличие тега и мультиархитектурного манифеста проверено по реестру GHCR).
- Сначала копируются только `pyproject.toml` и `uv.lock`, затем выполняется `uv sync --locked --no-dev` — слой с зависимостями кэшируется и не пересобирается при изменении кода.
- Затем копируется пакет `url_shortener`; запуск — `.venv/bin/uvicorn url_shortener.app:app --host 0.0.0.0 --port 8080` из рабочего каталога `/app`.
- `.dockerignore` исключает локальную `.venv/`, `__pycache__/`, `.pytest_cache/`, `.git/`, `.env`.

### `compose.yaml`

```yaml
services:
  redis:
    image: redis:7-alpine
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5
      start_period: 2s

  app:
    build: .
    environment:
      REDIS_URL: redis://redis:6379/0
      BASE_URL: http://localhost:8080
    ports:
      - "8080:8080"
    depends_on:
      redis:
        condition: service_healthy
```

- Сервис `redis` использует `redis:7-alpine`; готовность проверяется командой `redis-cli ping`.
- Сервис `app` собирается из `Dockerfile`, публикует порт `8080` на хосте, получает `REDIS_URL=redis://redis:6379/0` и `BASE_URL=http://localhost:8080`.
- `depends_on: condition: service_healthy` гарантирует запуск приложения только после успешного прохождения healthcheck Redis.

### Проверка конфигурации Compose

Конфигурация проверена командой `docker compose config` (использовался официальный standalone-бинарник Docker Compose v5.8.1): код возврата `0`, нормализованная конфигурация сохранена в [`docs/logs/compose-config.log`](docs/logs/compose-config.log):

```text
name: redis-url-shortener
services:
  app:
    environment:
      BASE_URL: http://localhost:8080
      REDIS_URL: redis://redis:6379/0
    ...
    depends_on:
      redis:
        condition: service_healthy
        required: true
    ports:
      - mode: ingress
        target: 8080
        published: "8080"
        protocol: tcp
  redis:
    image: redis:7-alpine
    healthcheck:
      test:
        - CMD
        - redis-cli
        - ping
      timeout: 3s
      interval: 5s
      retries: 5
      start_period: 2s
```

### Где выполнялся `docker compose up --build`

В локальной среде (Windows, без Docker Engine и без установленного дистрибутива WSL) запустить контейнеры было невозможно, поэтому:

- работа сервиса и все сценарии задания продемонстрированы реальным локальным запуском `uvicorn` + Redis (см. разделы выше и логи в `docs/logs/`);
- сборка образа и полноценный запуск `docker compose up --build -d` выполнены в GitHub Actions на `ubuntu-latest` (runner `ubuntu-26.04`, Docker 29.4.2, Docker Compose v5.1.3) в job **Docker Compose smoke test**: сборка образа, старт `redis` и `app`, проверка `/docs` и `/openapi.json`, создание ссылки, `docker compose exec redis redis-cli GET link:КОД`, `307`, `404`, `422`, `docker compose restart app` с повторной проверкой ссылки, сценарий коллизии и остановка стенда.

Запуск CI [`50394695463`](https://github.com/sacha45454-png/redis-url-shortener/actions/runs/50394695463) завершён успешно (`success`), оба job зелёные. Полный лог job приложен в [`docs/logs/compose-ci.log`](docs/logs/compose-ci.log):

```text
Swagger UI and OpenAPI are available
POST /links -> {"code":"8198d1","short_url":"http://localhost:8080/8198d1"}
Created code=8198d1 short_url=http://localhost:8080/8198d1
redis GET link:8198d1 -> https://example.org/
GET /links/8198d1 -> {"code":"8198d1","url":"https://example.org/"}
HTTP/1.1 307 Temporary Redirect
location: https://example.org/
404 for unknown codes and 422 for invalid URL confirmed
Restarting only the app service...
 Container redis-url-shortener-app-1 Restarting
 Container redis-url-shortener-app-1 Started
The link still works after docker compose restart app
POST collision URL -> {"code":"fd2ac0-1","short_url":"http://localhost:8080/fd2ac0-1"}
Collision resolved with suffix, previous mapping preserved
```

Фрагмент лога job `Build and start services`:

```text
Docker version 29.4.2, build 055a478
Docker Compose version v5.1.3
 Image redis:7-alpine Pulled
 Image redis-url-shortener-app Building
 ...
 #13 0.371 Using CPython 3.11.18 interpreter at: /usr/local/bin/python3
 #13 0.374 Resolved 26 packages in 0.88ms
 #13 0.801 Installed 15 packages in 154ms
 Image redis-url-shortener-app Built
 Container redis-url-shortener-redis-1 Started
 Container redis-url-shortener-redis-1 Healthy
 Container redis-url-shortener-app-1 Started
 Container redis-url-shortener-app-1 Healthy
```

Актуальный статус — badge в начале README и [вкладка Actions](https://github.com/sacha45454-png/redis-url-shortener/actions/workflows/ci.yml).

## CI: GitHub Actions

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) запускается на `push` в `main`, на `pull_request` и вручную (`workflow_dispatch`) и содержит два job:

1. **`pytest: Python 3.11 + Redis 6380`** — сервис-контейнер `redis:7-alpine` с портом `127.0.0.1:6380:6379` и healthcheck; шаги: `uv python install 3.11`, `uv sync --locked`, `uv run python --version`, `uv run --locked pytest -q`.
2. **`Docker Compose smoke test`** — `docker compose up --build -d --wait`, затем сквозная проверка API и Redis, `docker compose restart app`, сценарий коллизии; при ошибке выводятся логи `docker compose logs`, в конце всегда выполняется `docker compose down -v`.

### Результат запуска CI

Запуск [`50394695463`](https://github.com/sacha45454-png/redis-url-shortener/actions/runs/50394695463) от коммита `3e163ee`, статус `completed`, conclusion `success`:

| Job | Результат | Ключевые строки лога |
|---|---|---|
| `pytest: Python 3.11 + Redis 6380` | success | `Installed Python 3.11.18`, `Python 3.11.18`, `9 passed, 1 warning in 0.72s` |
| `Docker Compose smoke test` | success | образ собран, Redis `Healthy`, все проверки API/редиректа/рестарта/коллизии пройдены |

Полные логи job: [`docs/logs/pytest-ci.log`](docs/logs/pytest-ci.log) и [`docs/logs/compose-ci.log`](docs/logs/compose-ci.log). В job `pytest` используется сервис-контейнер `redis:7-alpine` на `127.0.0.1:6380`; в job `compose` — `docker compose up --build -d --wait` на `ubuntu-26.04` с Docker 29.4.2 и Docker Compose v5.1.3.

## Среда выполнения

| Компонент | Версия |
|---|---|
| ОС локальной проверки | Windows, PowerShell |
| `uv` | 0.14.0 |
| Python (через `uv`, из `.python-version`) | 3.11.18 |
| FastAPI / Pydantic / redis-py / uvicorn | 0.168.3 / 2.14.4 / 8.2.1 / 0.58.0 |
| pytest / httpx (dev) | 9.2.0 / 0.29.0 |
| Redis для локальной демонстрации | 8.12.2 (Windows-сборка; в Compose и CI — `redis:7-alpine`) |
| Docker Compose (только `config`) | v5.8.1 |

Версии зафиксированы в [`uv.lock`](uv.lock) и [`docs/logs/versions.log`](docs/logs/versions.log).

## Соответствие критериям оценивания

| Критерий | Где смотреть |
|---|---|
| Три операции API, корректные ответы и валидация | `url_shortener/app.py`, `url_shortener/schemas.py`; разделы [API](#api) и [Результаты проверки API](#результаты-проверки-api) |
| Хранение данных в Redis, асинхронные вызовы и жизненный цикл клиента | `url_shortener/redis_client.py`, `lifespan` в `app.py`; [Проверка шага 4](#проверка-шага-4-чтение-и-запись-в-redis) |
| Повторная отправка URL и обработка коллизий без перезаписи | `url_shortener/repository.py`; [Сценарий коллизии](#сценарий-коллизии-как-повторить), тесты `test_repeated_url_returns_same_code`, `test_collision_*` |
| Воспроизводимый запуск через Docker Compose | `Dockerfile`, `compose.yaml`, `.dockerignore`; [Docker Compose и Dockerfile](#docker-compose-и-dockerfile), job `Docker Compose smoke test` в CI |
| Управление зависимостями через uv | `pyproject.toml`, `uv.lock`, `.python-version`; команды `uv sync --locked`, `uv run --locked pytest -q` |
| Автоматические проверки на pytest | `tests/test_links.py`; [Тесты pytest](#тесты-pytest), `docs/logs/pytest.log`, `docs/logs/pytest-individual.log` |
| README и результаты проверок | этот файл; `docs/logs/`, `docs/screenshots/` |

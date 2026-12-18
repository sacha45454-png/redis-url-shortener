"""Тесты API сервиса сокращения ссылок.

Требуется отдельный Redis на localhost:6380 (база 15). Перед каждым тестом
очищается только эта база; приложение работает через redis.asyncio, а для
подготовки данных в тестах используется синхронный клиент redis.Redis.
"""
import hashlib

import pytest
import redis
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from url_shortener.app import app
from url_shortener.repository import MAX_CODE_ATTEMPTS

TEST_REDIS_HOST = "localhost"
TEST_REDIS_PORT = 6380
TEST_REDIS_DB = 15
TEST_REDIS_URL = f"redis://{TEST_REDIS_HOST}:{TEST_REDIS_PORT}/{TEST_REDIS_DB}"
BASE_URL = "http://localhost:8080"


def base_code(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:6]


@pytest.fixture
def redis_sync():
    client = redis.Redis(
        host=TEST_REDIS_HOST,
        port=TEST_REDIS_PORT,
        db=TEST_REDIS_DB,
        decode_responses=True,
    )
    client.flushdb()
    try:
        yield client
    finally:
        client.close()


@pytest.fixture
def client(monkeypatch, redis_sync):
    monkeypatch.setenv("REDIS_URL", TEST_REDIS_URL)
    monkeypatch.setenv("BASE_URL", BASE_URL)
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


def test_create_and_lookup(client):
    url = "https://example.org/"
    response = client.post("/links", json={"url": url})
    assert response.status_code == 201
    data = response.json()
    assert set(data) == {"code", "short_url"}
    assert len(data["code"]) == 6
    assert data["short_url"] == f"{BASE_URL}/{data['code']}"

    lookup = client.get(f"/links/{data['code']}")
    assert lookup.status_code == 200
    assert lookup.json() == {"code": data["code"], "url": url}


def test_redirect(client):
    url = "https://example.org/articles/42"
    normalized = str(HttpUrl(url))
    created = client.post("/links", json={"url": url})
    assert created.status_code == 201

    response = client.get(f"/{created.json()['code']}")
    assert response.status_code == 307
    assert response.headers["location"] == normalized


@pytest.mark.parametrize("payload", [{}, {"url": "example"}])
def test_invalid_input(client, payload):
    response = client.post("/links", json=payload)
    assert response.status_code == 422


def test_unknown_code(client):
    assert client.get("/links/unknown").status_code == 404
    assert client.get("/unknown").status_code == 404


def test_docs_and_openapi_available(client):
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    assert {"/links", "/links/{code}", "/{code}"} <= set(schema.json()["paths"])


def test_repeated_url_returns_same_code(client):
    url = "https://example.org/"
    first = client.post("/links", json={"url": url})
    second = client.post("/links", json={"url": url})
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["code"] == second.json()["code"]


def test_collision_appends_suffix_and_keeps_existing(client, redis_sync):
    url = "https://example.org/"
    base = base_code(url)
    redis_sync.set(f"link:{base}", "https://other.example/")

    response = client.post("/links", json={"url": url})
    assert response.status_code == 201
    data = response.json()
    assert data["code"] == f"{base}-1"
    assert data["short_url"] == f"{BASE_URL}/{base}-1"

    assert client.get(f"/links/{base}-1").json() == {"code": f"{base}-1", "url": url}
    assert client.get(f"/links/{base}").json() == {"code": base, "url": "https://other.example/"}

    redirect = client.get(f"/{base}")
    assert redirect.status_code == 307
    assert redirect.headers["location"] == "https://other.example/"


def test_collision_exhaustion_returns_503(client, redis_sync):
    url = "https://example.org/"
    base = base_code(url)
    for attempt in range(MAX_CODE_ATTEMPTS):
        candidate = base if attempt == 0 else f"{base}-{attempt}"
        redis_sync.set(f"link:{candidate}", f"https://occupied-{attempt}.example/")

    response = client.post("/links", json={"url": url})
    assert response.status_code == 503

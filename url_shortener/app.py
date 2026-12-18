"""FastAPI-приложение сервиса сокращения ссылок."""
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import RedirectResponse

from .redis_client import RedisClient
from .repository import CodeGenerationError, LinkRepository
from .schemas import LinkCreate, LinkCreated, LinkInfo

DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_BASE_URL = "http://localhost:8080"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Создаёт Redis-клиент и репозиторий один раз на процесс приложения."""
    redis_url = os.getenv("REDIS_URL", DEFAULT_REDIS_URL)
    redis_client = RedisClient(redis_url)
    app.state.redis = redis_client
    app.state.links = LinkRepository(redis_client)
    app.state.base_url = os.getenv("BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    try:
        yield
    finally:
        await redis_client.close()


app = FastAPI(title="URL Shortener", version="1.0.0", lifespan=lifespan)


@app.post("/links", response_model=LinkCreated, status_code=status.HTTP_201_CREATED)
async def create_link(payload: LinkCreate, request: Request) -> LinkCreated:
    """Создаёт короткую ссылку для URL или возвращает уже существующий код."""
    url = str(payload.url)
    repository: LinkRepository = request.app.state.links
    try:
        code = await repository.create(url)
    except CodeGenerationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not generate a unique short code",
        ) from error
    short_url = f"{request.app.state.base_url}/{code}"
    return LinkCreated(code=code, short_url=short_url)


@app.get("/links/{code}", response_model=LinkInfo)
async def get_link(code: str, request: Request) -> LinkInfo:
    """Возвращает исходный URL по короткому коду."""
    repository: LinkRepository = request.app.state.links
    url = await repository.get_url(code)
    if url is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return LinkInfo(code=code, url=url)


@app.get("/{code}")
async def redirect_to_url(code: str, request: Request) -> RedirectResponse:
    """Перенаправляет на исходный URL по короткому коду (объявлен после /links/...)."""
    repository: LinkRepository = request.app.state.links
    url = await repository.get_url(code)
    if url is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return RedirectResponse(url=url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

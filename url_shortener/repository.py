"""Репозиторий ссылок: генерация коротких кодов и работа с Redis."""
import hashlib
from typing import Protocol

KEY_PREFIX = "link:"
MAX_CODE_ATTEMPTS = 10
CODE_LENGTH = 6


class CodeGenerationError(Exception):
    """Не удалось подобрать свободный короткий код за отведённое число попыток."""


class RedisLike(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def set_if_absent(self, key: str, value: str) -> bool: ...


def base_code(url: str) -> str:
    """Возвращает первые шесть hex-символов SHA-256 от UTF-8 представления URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:CODE_LENGTH]


class LinkRepository:
    """Создаёт короткие коды и находит по ним исходные URL."""

    def __init__(self, redis: RedisLike, max_attempts: int = MAX_CODE_ATTEMPTS) -> None:
        self._redis = redis
        self._max_attempts = max_attempts

    @staticmethod
    def _key(code: str) -> str:
        return f"{KEY_PREFIX}{code}"

    async def create(self, url: str) -> str:
        """Подбирает свободный код для URL, не перезаписывая существующие ссылки.

        Сначала проверяется базовый код из SHA-256. Если ключ уже занят тем же URL,
        возвращается существующий код. Если другим URL — перебираются суффиксы
        -1, -2, ...; каждый кандидат резервируется атомарной операцией SET NX.
        """
        base = base_code(url)
        for attempt in range(self._max_attempts):
            candidate = base if attempt == 0 else f"{base}-{attempt}"
            key = self._key(candidate)
            if await self._redis.set_if_absent(key, url):
                return candidate
            if await self._redis.get(key) == url:
                return candidate
        raise CodeGenerationError(
            f"Could not reserve a short code for {url!r} "
            f"after {self._max_attempts} attempts"
        )

    async def get_url(self, code: str) -> str | None:
        """Возвращает URL по короткому коду или None, если код неизвестен."""
        return await self._redis.get(self._key(code))

"""Асинхронная обёртка над Redis для операций с ключами ссылок."""
from redis import asyncio as redis_asyncio


class RedisClient:
    """Обёртка над redis.asyncio с двумя операциями: get и set_if_absent."""

    def __init__(self, url: str) -> None:
        self._client = redis_asyncio.from_url(url, decode_responses=True)

    async def get(self, key: str) -> str | None:
        """Возвращает строковое значение ключа или None, если ключа нет."""
        value = await self._client.get(key)
        return value if isinstance(value, str) else None

    async def set_if_absent(self, key: str, value: str) -> bool:
        """Атомарно записывает значение, только если ключа ещё нет (SET ... NX)."""
        result = await self._client.set(key, value, nx=True)
        return bool(result)

    async def close(self) -> None:
        """Закрывает соединение с Redis при остановке приложения."""
        await self._client.aclose()

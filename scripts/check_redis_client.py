"""Проверка шага 4: чтение и запись через RedisClient (SET NX).

Запуск из корня проекта (Redis должен быть доступен по REDIS_URL):

    uv run python -m scripts.check_redis_client

Скрипт удаляет только служебный ключ ``check:set-if-absent``, записывает
первое значение, читает его, пытается записать второе значение с тем же
ключом и убеждается, что повторная запись отклонена, а исходное значение
сохранилось.
"""
import asyncio
import os

from redis import Redis as SyncRedis

from url_shortener.redis_client import RedisClient

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
KEY = "check:set-if-absent"


async def main() -> None:
    # Удаляем служебный ключ синхронным клиентом, чтобы проверку можно было
    # повторять без ручной очистки Redis.
    sync_client = SyncRedis.from_url(REDIS_URL, decode_responses=True)
    sync_client.delete(KEY)
    sync_client.close()

    client = RedisClient(REDIS_URL)
    try:
        before = await client.get(KEY)
        print(f"get({KEY!r}) до записи -> {before!r}")

        first = await client.set_if_absent(KEY, "first-value")
        print(f"set_if_absent({KEY!r}, 'first-value') -> {first!r}")

        stored = await client.get(KEY)
        print(f"get({KEY!r}) после первой записи -> {stored!r}")

        second = await client.set_if_absent(KEY, "second-value")
        print(f"set_if_absent({KEY!r}, 'second-value') -> {second!r}")

        unchanged = await client.get(KEY)
        print(f"get({KEY!r}) после повторной попытки -> {unchanged!r}")
    finally:
        await client.close()

    assert before is None
    assert first is True
    assert stored == "first-value"
    assert second is False
    assert unchanged == "first-value"
    print("Проверка пройдена: повторная запись отклонена, исходное значение сохранено.")


if __name__ == "__main__":
    asyncio.run(main())

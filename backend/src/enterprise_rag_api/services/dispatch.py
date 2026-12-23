"""Optional Redis notification for workers; SQL jobs remain the durable queue."""

from typing import Protocol

from enterprise_rag_api.core.config import Settings


class JobDispatcher(Protocol):
    def enqueue(self, job_id: str) -> None: ...


class DatabaseQueueDispatcher:
    """No-op notifier: workers can claim durable queued rows from PostgreSQL."""

    def enqueue(self, job_id: str) -> None:
        return None


class RedisListDispatcher:
    def __init__(self, redis_url: str, queue_name: str):
        from redis import Redis

        self.client = Redis.from_url(redis_url, decode_responses=True)
        self.queue_name = queue_name

    def enqueue(self, job_id: str) -> None:
        self.client.rpush(self.queue_name, job_id)


def build_dispatcher(settings: Settings) -> JobDispatcher:
    if settings.redis_url:
        return RedisListDispatcher(settings.redis_url, settings.redis_queue_name)
    return DatabaseQueueDispatcher()

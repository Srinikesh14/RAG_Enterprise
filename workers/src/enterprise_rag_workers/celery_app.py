"""Optional Celery application configured from environment variables."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any


class _LocalTask:
    def __init__(self, function: Callable[..., Any], name: str) -> None:
        self.run = function
        self.name = name
        self.__name__ = function.__name__

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self.run(*args, **kwargs)

    def delay(self, *_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("Celery is not installed; install workers[celery] to enqueue tasks")

    def apply_async(self, *_args: Any, **_kwargs: Any) -> None:
        return self.delay()


class _LocalApp:
    """Keep task functions importable in installs that intentionally omit Celery."""

    conf: dict[str, Any] = {}

    def task(
        self, *, name: str | None = None, **_options: Any
    ) -> Callable[[Callable[..., Any]], _LocalTask]:
        def decorate(function: Callable[..., Any]) -> _LocalTask:
            return _LocalTask(function, name or function.__name__)

        return decorate


try:
    from celery import Celery
except ImportError:  # pragma: no cover - depends on optional deployment extra
    celery_app: Any = _LocalApp()
else:
    broker_url = os.getenv("CELERY_BROKER_URL") or os.getenv("REDIS_URL")
    result_backend = os.getenv("CELERY_RESULT_BACKEND")
    celery_app = Celery(
        "enterprise_rag_workers",
        broker=broker_url or "memory://",
        backend=result_backend,
        include=[
            "enterprise_rag_workers.tasks.ingestion",
            "enterprise_rag_workers.tasks.reconciliation",
            "enterprise_rag_workers.tasks.sync",
        ],
    )
    celery_app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_track_started=True,
        task_always_eager=os.getenv(
            "CELERY_TASK_ALWAYS_EAGER", "true" if not broker_url else "false"
        )
        .strip()
        .lower()
        in {"1", "true", "yes", "on"},
        task_eager_propagates=True,
    )
    from enterprise_rag_workers.schedules import build_beat_schedule

    celery_app.conf.beat_schedule = build_beat_schedule()

"""Event-ingestion contract for external event buses and backend producers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from enterprise_rag_integrations import validate_connector_config

from enterprise_rag_workers.tasks.ingestion import retry_ingestion
from enterprise_rag_workers.tasks.reconciliation import reconcile_source
from enterprise_rag_workers.tasks.sync import sync_source


@dataclass(frozen=True, slots=True)
class WorkerEvent:
    event_id: str
    event_type: str
    payload: dict[str, Any]

    @classmethod
    def from_value(cls, value: WorkerEvent | dict[str, Any]) -> WorkerEvent:
        if isinstance(value, cls):
            event = value
        elif isinstance(value, dict):
            event = cls(
                event_id=str(value.get("event_id", "")),
                event_type=str(value.get("event_type", "")),
                payload=value.get("payload", {}),
            )
        else:
            raise TypeError("event must be a WorkerEvent or dictionary")
        if not isinstance(event.payload, dict):
            raise ValueError("event payload must be an object")
        if not event.event_id.strip() or not event.event_type.strip():
            raise ValueError("event_id and event_type are required")
        return event


EVENT_TASKS = {
    "source.sync.requested": sync_source,
    "source.reconcile.requested": reconcile_source,
    "ingestion.retry.requested": retry_ingestion,
}


def ingest_event(
    value: WorkerEvent | dict[str, Any],
    *,
    dispatcher: Callable[[Any, dict[str, Any]], Any] | None = None,
) -> Any:
    """Validate an incoming event and enqueue its matching worker task."""
    event = WorkerEvent.from_value(value)
    try:
        task = EVENT_TASKS[event.event_type]
    except KeyError as exc:
        raise ValueError(f"Unsupported worker event type: {event.event_type}") from exc
    payload = event.payload
    connector_type = payload.get("connector_type")
    connector_config = payload.get("connector_config", {})
    if not isinstance(connector_type, str) or not connector_type:
        raise ValueError("event payload requires connector_type")
    if not isinstance(connector_config, dict):
        raise ValueError("event payload connector_config must be an object")
    validate_connector_config(connector_type, connector_config)
    kwargs = {
        "connector_type": connector_type,
        "connector_config": connector_config,
        "job_id": str(payload.get("job_id", event.event_id)),
    }
    if dispatcher:
        return dispatcher(task, kwargs)
    return task.apply_async(kwargs=kwargs)

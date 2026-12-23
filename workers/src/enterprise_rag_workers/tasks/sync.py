"""Source sync tasks and periodic sync entry point."""

from __future__ import annotations

import json
import os
from typing import Any

from enterprise_rag_integrations import validate_connector_config

from enterprise_rag_workers.celery_app import celery_app
from enterprise_rag_workers.runtime import load_handler, run_ingestion


def scheduled_sources() -> list[dict[str, Any]]:
    """Read non-secret source definitions from RAG_SCHEDULED_SOURCES JSON."""
    raw = os.getenv("RAG_SCHEDULED_SOURCES", "[]")
    try:
        sources = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("RAG_SCHEDULED_SOURCES must be a JSON array") from exc
    if not isinstance(sources, list) or any(
        not isinstance(source, dict)
        or not isinstance(source.get("connector_type"), str)
        or not isinstance(source.get("connector_config", {}), dict)
        for source in sources
    ):
        raise RuntimeError(
            "RAG_SCHEDULED_SOURCES entries require connector_type and connector_config objects"
        )
    for source in sources:
        validate_connector_config(source["connector_type"], source.get("connector_config", {}))
    return sources


@celery_app.task(
    name="enterprise_rag_workers.sync_source",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def sync_source(
    connector_type: str,
    connector_config: dict[str, Any],
    job_id: str | None = None,
) -> dict[str, Any]:
    """Synchronize a source through the same idempotent document handler as ingestion."""
    return run_ingestion(
        connector_type,
        connector_config,
        job_id=job_id,
        handler=load_handler("RAG_INGESTION_HANDLER"),
    )


@celery_app.task(
    name="enterprise_rag_workers.sync_registered_sources",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def sync_registered_sources() -> dict[str, Any]:
    """Run configured source syncs from a beat schedule."""
    handler = load_handler("RAG_INGESTION_HANDLER")
    results = [
        run_ingestion(
            source["connector_type"],
            source.get("connector_config", {}),
            job_id=source.get("job_id"),
            handler=handler,
        )
        for source in scheduled_sources()
    ]
    return {"sources": len(results), "results": results, "status": "completed"}

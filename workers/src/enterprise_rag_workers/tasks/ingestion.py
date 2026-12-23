"""Ingestion and explicit retry Celery tasks."""

from __future__ import annotations

from typing import Any

from enterprise_rag_workers.celery_app import celery_app
from enterprise_rag_workers.runtime import load_handler, run_ingestion


@celery_app.task(
    name="enterprise_rag_workers.ingest_source",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def ingest_source(
    connector_type: str,
    connector_config: dict[str, Any],
    job_id: str | None = None,
) -> dict[str, Any]:
    """Fetch a source and invoke the deployment-provided document ingestion handler."""
    return run_ingestion(
        connector_type,
        connector_config,
        job_id=job_id,
        handler=load_handler("RAG_INGESTION_HANDLER"),
    )


@celery_app.task(
    name="enterprise_rag_workers.retry_ingestion",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def retry_ingestion(
    connector_type: str,
    connector_config: dict[str, Any],
    job_id: str,
) -> dict[str, Any]:
    """Replay ingestion for an existing job; handlers should be idempotent on job/document IDs."""
    return run_ingestion(
        connector_type,
        connector_config,
        job_id=job_id,
        handler=load_handler("RAG_INGESTION_HANDLER"),
    )

"""Source inventory reconciliation task."""

from __future__ import annotations

from typing import Any

from enterprise_rag_workers.celery_app import celery_app
from enterprise_rag_workers.runtime import load_handler, run_reconciliation


@celery_app.task(
    name="enterprise_rag_workers.reconcile_source",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def reconcile_source(
    connector_type: str,
    connector_config: dict[str, Any],
    job_id: str | None = None,
) -> dict[str, Any]:
    """Discover a source's current inventory and invoke the configured reconciliation hook."""
    return run_reconciliation(
        connector_type,
        connector_config,
        job_id=job_id,
        handler=load_handler("RAG_RECONCILIATION_HANDLER"),
    )

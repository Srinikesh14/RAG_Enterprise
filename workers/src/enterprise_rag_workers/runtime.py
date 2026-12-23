"""Worker-side connector execution and environment-configured processing hooks."""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable
from typing import Any

from enterprise_rag_integrations import SourceDocument, create_connector

DocumentHandler = Callable[[SourceDocument, str | None], Any]
ReconciliationHandler = Callable[[str, list[SourceDocument], str | None], Any]


def load_handler(variable: str) -> Callable[..., Any]:
    """Load a ``module:callable`` hook path from the environment."""
    target = os.getenv(variable, "")
    if ":" not in target:
        raise RuntimeError(f"{variable} must be set to 'module.path:callable_name'")
    module_name, attribute = target.split(":", maxsplit=1)
    if not module_name or not attribute:
        raise RuntimeError(f"{variable} must be set to 'module.path:callable_name'")
    handler = getattr(importlib.import_module(module_name), attribute, None)
    if not callable(handler):
        raise RuntimeError(f"{variable} does not resolve to a callable")
    return handler


def run_ingestion(
    connector_type: str,
    connector_config: dict[str, Any],
    *,
    job_id: str | None = None,
    handler: DocumentHandler,
) -> dict[str, Any]:
    """Fetch source documents and pass them to the injected ingestion boundary."""
    connector = create_connector(connector_type, connector_config)
    documents = connector.fetch()
    for document in documents:
        handler(document, job_id)
    return {
        "connector": connector_type,
        "job_id": job_id,
        "processed": len(documents),
        "status": "completed",
    }


def run_reconciliation(
    connector_type: str,
    connector_config: dict[str, Any],
    *,
    job_id: str | None = None,
    handler: ReconciliationHandler,
) -> dict[str, Any]:
    """Discover the current source inventory and hand it to persistence reconciliation."""
    connector = create_connector(connector_type, connector_config)
    documents = connector.fetch()
    handler(connector_type, documents, job_id)
    return {
        "connector": connector_type,
        "job_id": job_id,
        "discovered": len(documents),
        "status": "completed",
    }

"""Environment-driven Celery Beat schedule definitions."""

from __future__ import annotations

import json
import os
from datetime import timedelta
from typing import Any


def build_beat_schedule() -> dict[str, dict[str, Any]]:
    """Enable a periodic sync only when an interval and source list are configured."""
    raw_interval = os.getenv("SOURCE_SYNC_INTERVAL_SECONDS", "")
    if not raw_interval.strip():
        return {}
    try:
        interval = int(raw_interval)
    except ValueError as exc:
        raise RuntimeError("SOURCE_SYNC_INTERVAL_SECONDS must be an integer") from exc
    if interval < 1:
        raise RuntimeError("SOURCE_SYNC_INTERVAL_SECONDS must be greater than zero")
    raw_sources = os.getenv("RAG_SCHEDULED_SOURCES", "").strip()
    if not raw_sources:
        return {}
    try:
        sources = json.loads(raw_sources)
    except json.JSONDecodeError as exc:
        raise RuntimeError("RAG_SCHEDULED_SOURCES must be a JSON array") from exc
    if not isinstance(sources, list):
        raise RuntimeError("RAG_SCHEDULED_SOURCES must be a JSON array")
    if not sources:
        return {}
    try:
        from celery.schedules import schedule
    except ImportError:
        return {}
    return {
        "sync-registered-sources": {
            "task": "enterprise_rag_workers.sync_registered_sources",
            "schedule": schedule(timedelta(seconds=interval)),
        }
    }

from __future__ import annotations

from typing import Any

import pytest
from enterprise_rag_integrations import SourceDocument

from enterprise_rag_workers import runtime
from enterprise_rag_workers.events import ingest_event
from enterprise_rag_workers.schedules import build_beat_schedule
from enterprise_rag_workers.tasks.sync import scheduled_sources


class FakeConnector:
    def fetch(self) -> list[SourceDocument]:
        return [SourceDocument(source_id="1", uri="file:///one", content="text")]


def test_ingestion_passes_each_document_to_configured_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime, "create_connector", lambda *_args, **_kwargs: FakeConnector())
    received: list[tuple[str, str | None]] = []

    result = runtime.run_ingestion(
        "filesystem",
        {"root": "unused"},
        job_id="job-1",
        handler=lambda document, job_id: received.append((document.source_id, job_id)),
    )

    assert result == {
        "connector": "filesystem",
        "job_id": "job-1",
        "processed": 1,
        "status": "completed",
    }
    assert received == [("1", "job-1")]


def test_reconciliation_invokes_handler_with_source_inventory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime, "create_connector", lambda *_args, **_kwargs: FakeConnector())
    received: list[tuple[str, int, str | None]] = []

    result = runtime.run_reconciliation(
        "filesystem",
        {},
        job_id="reconcile-1",
        handler=lambda name, documents, job_id: received.append((name, len(documents), job_id)),
    )

    assert result["discovered"] == 1
    assert received == [("filesystem", 1, "reconcile-1")]


def test_event_ingestion_routes_valid_event_and_rejects_unknown_type() -> None:
    dispatched: list[tuple[str, dict[str, Any]]] = []
    result = ingest_event(
        {
            "event_id": "event-1",
            "event_type": "source.sync.requested",
            "payload": {"connector_type": "filesystem", "connector_config": {"root": "docs"}},
        },
        dispatcher=lambda task, kwargs: dispatched.append((task.name, kwargs)) or "queued",
    )

    assert result == "queued"
    assert dispatched[0][0] == "enterprise_rag_workers.sync_source"
    assert dispatched[0][1]["job_id"] == "event-1"
    with pytest.raises(ValueError, match="Unsupported"):
        ingest_event({"event_id": "x", "event_type": "unknown", "payload": {}})
    with pytest.raises(ValueError, match="environment variable"):
        ingest_event(
            {
                "event_id": "event-2",
                "event_type": "source.sync.requested",
                "payload": {
                    "connector_type": "rest_api",
                    "connector_config": {
                        "endpoint": "https://example.test",
                        "token": "must-not-be-queued",
                    },
                },
            },
            dispatcher=lambda *_args: pytest.fail("invalid config must not be queued"),
        )


def test_periodic_schedule_requires_interval_and_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_SYNC_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("RAG_SCHEDULED_SOURCES", raising=False)
    assert build_beat_schedule() == {}

    monkeypatch.setenv("SOURCE_SYNC_INTERVAL_SECONDS", "60")
    monkeypatch.setenv("RAG_SCHEDULED_SOURCES", "[]")
    assert build_beat_schedule() == {}
    monkeypatch.setenv(
        "RAG_SCHEDULED_SOURCES",
        '[{"connector_type":"filesystem","connector_config":{"root":"docs"}}]',
    )
    schedule = build_beat_schedule()
    assert "sync-registered-sources" in schedule
    assert (
        schedule["sync-registered-sources"]["task"]
        == "enterprise_rag_workers.sync_registered_sources"
    )


def test_scheduled_sources_validates_json_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAG_SCHEDULED_SOURCES", "not-json")
    with pytest.raises(RuntimeError, match="JSON array"):
        scheduled_sources()

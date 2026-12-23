from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from enterprise_rag_integrations import CONNECTOR_TYPES, SourceDocument, create_connector
from enterprise_rag_integrations.filesystem import LocalFilesystemConnector
from enterprise_rag_integrations.google_drive import GoogleDriveConnector
from enterprise_rag_integrations.rest import RestApiConnector
from enterprise_rag_integrations.web import html_to_text


def test_connector_registry_exposes_requested_sources() -> None:
    assert set(CONNECTOR_TYPES) == {
        "filesystem",
        "url",
        "s3",
        "postgres",
        "mongodb",
        "rest_api",
        "google_drive",
        "sharepoint",
        "confluence",
    }


def test_filesystem_connector_reads_and_hashes_supported_files() -> None:
    fixture_dir = Path(__file__).parent / "fixtures"
    documents = LocalFilesystemConnector(fixture_dir).fetch()

    assert len(documents) == 1
    assert documents[0].source_id == "readme.md"
    assert documents[0].content == "Connector fixture content.\n"
    assert len(documents[0].checksum) == 64


def test_rest_connector_uses_environment_token_and_normalizes_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Response(io.BytesIO):
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *_args: object) -> None:
            self.close()

    request_headers: dict[str, str] = {}

    def fake_urlopen(request: object, timeout: float) -> Response:
        request_headers.update(request.header_items())
        assert timeout == 10
        return Response(
            json.dumps({"results": [{"id": 7, "title": "Doc", "content": "body"}]}).encode()
        )

    monkeypatch.setenv("TEST_REST_TOKEN", "test-token")
    monkeypatch.setattr("enterprise_rag_integrations.rest.urlopen", fake_urlopen)
    documents = RestApiConnector(
        "https://example.test/items",
        token_env="TEST_REST_TOKEN",
    ).fetch()

    assert request_headers["Authorization"] == "Bearer test-token"
    assert documents[0].source_id == "7"
    assert documents[0].content == "body"


def test_credentials_are_environment_only_and_missing_token_is_explicit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TEST_DRIVE_TOKEN", raising=False)
    connector = GoogleDriveConnector(token_env="TEST_DRIVE_TOKEN")

    with pytest.raises(RuntimeError, match="TEST_DRIVE_TOKEN"):
        _ = connector.headers


def test_read_only_postgres_query_is_required() -> None:
    with pytest.raises(ValueError, match="only SELECT"):
        create_connector("postgres", {"query": "DELETE FROM documents"})


def test_connector_configuration_rejects_inline_credentials() -> None:
    with pytest.raises(ValueError, match="environment variable"):
        create_connector("rest_api", {"endpoint": "https://example.test", "token": "secret"})
    with pytest.raises(ValueError, match="must not embed credentials"):
        create_connector("url", {"url": "https://user:password@example.test"})


def test_html_extraction_omits_script_content() -> None:
    assert html_to_text("<h1>Title</h1><script>hidden()</script><p>Visible</p>") == "Title Visible"


def test_external_connector_live_status_marks_unverified_access() -> None:
    assert "mocked-live limitation" in GoogleDriveConnector.live_status


def test_source_document_requires_identifier_and_uri() -> None:
    with pytest.raises(ValueError, match="source_id"):
        SourceDocument(source_id="", uri="file:///a", content="body")

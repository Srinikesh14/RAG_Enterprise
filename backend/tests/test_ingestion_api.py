from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from enterprise_rag_api.core.config import Settings
from enterprise_rag_api.db.models import Document, IngestionJob
from enterprise_rag_api.main import create_app
from enterprise_rag_api.services.storage import InMemoryObjectStorage


@pytest.fixture
def client() -> Iterator[TestClient]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    storage = InMemoryObjectStorage()
    app = create_app(
        settings=Settings(
            database_url="sqlite://",
            auto_create_schema=True,
            storage_backend="memory",
        ),
        engine=engine,
        storage=storage,
    )
    with TestClient(app) as test_client:
        test_client.app.state.test_storage = storage
        yield test_client
    engine.dispose()


def test_upload_metadata_list_delete_lifecycle(client: TestClient) -> None:
    response = client.post(
        "/api/v1/ingestion/upload",
        headers={"X-Tenant-ID": "tenant-a"},
        files={"file": ("sample.txt", b"important data", "text/plain")},
    )

    assert response.status_code == 202
    result = response.json()
    document_id = result["document"]["id"]
    job_id = result["job"]["id"]
    assert result["document"]["checksum"]
    assert result["job"]["status"] == "queued"
    assert (
        client.app.state.test_storage.get(_storage_key_for(client, document_id))
        == b"important data"
    )

    updated = client.patch(
        f"/api/v1/documents/{document_id}/metadata",
        headers={"X-Tenant-ID": "tenant-a"},
        json={"metadata": {"department": "finance"}},
    )
    assert updated.status_code == 200
    assert updated.json()["metadata"]["department"] == "finance"
    assert (
        client.get(f"/api/v1/ingestion/jobs/{job_id}", headers={"X-Tenant-ID": "tenant-a"}).json()[
            "status"
        ]
        == "queued"
    )
    assert client.get("/api/v1/documents", headers={"X-Tenant-ID": "tenant-a"}).json()["total"] == 1
    assert client.get("/api/v1/documents", headers={"X-Tenant-ID": "tenant-b"}).json()["total"] == 0

    assert (
        client.delete(
            f"/api/v1/documents/{document_id}", headers={"X-Tenant-ID": "tenant-a"}
        ).status_code
        == 204
    )
    assert client.get("/api/v1/documents", headers={"X-Tenant-ID": "tenant-a"}).json()["total"] == 0
    assert (
        client.get(f"/api/v1/ingestion/jobs/{job_id}", headers={"X-Tenant-ID": "tenant-a"}).json()[
            "status"
        ]
        == "cancelled"
    )
    assert client.app.state.test_storage.objects == {}


def test_url_source_sync_and_invalid_url(client: TestClient) -> None:
    url_result = client.post(
        "/api/v1/ingestion/url",
        headers={"X-Tenant-ID": "tenant-a"},
        json={"url": "https://example.com/feed", "metadata": {"owner": "ops"}},
    )
    assert url_result.status_code == 202
    assert url_result.json()["document"]["metadata"]["url"] == "https://example.com/feed"

    source = client.post(
        "/api/v1/sources",
        headers={"X-Tenant-ID": "tenant-a"},
        json={
            "name": "Team feed",
            "source_type": "url",
            "config": {"url": "https://example.com/feed"},
        },
    )
    assert source.status_code == 201
    assert source.json()["config"]["url"] == "https://example.com/feed"
    job = client.post(
        f"/api/v1/sources/{source.json()['id']}/sync",
        headers={"X-Tenant-ID": "tenant-a"},
    )
    assert job.status_code == 202
    assert job.json()["source_id"] == source.json()["id"]
    assert (
        client.post(
            "/api/v1/ingestion/url",
            json={"url": "ftp://example.com/not-http"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/ingestion/url",
            headers={"X-Tenant-ID": "tenant-a"},
            json={"url": "http://127.0.0.1/private"},
        ).status_code
        == 409
    )


def test_upload_signature_duplicate_and_empty(client: TestClient) -> None:
    first = client.post(
        "/api/v1/ingestion/upload",
        headers={"X-Tenant-ID": "tenant-a"},
        files={"file": ("a.txt", b"same content", "text/plain")},
    )
    duplicate = client.post(
        "/api/v1/ingestion/upload",
        headers={"X-Tenant-ID": "tenant-a"},
        files={"file": ("b.txt", b"same content", "text/plain")},
    )
    invalid_signature = client.post(
        "/api/v1/ingestion/upload",
        headers={"X-Tenant-ID": "tenant-a"},
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
    )

    assert first.status_code == 202
    assert duplicate.status_code == 202
    assert duplicate.json()["document"]["id"] == first.json()["document"]["id"]
    assert invalid_signature.status_code == 409


def test_parse_preview_returns_canonical_document(client: TestClient) -> None:
    response = client.post(
        "/api/v1/ingestion/parse-preview",
        headers={"X-Tenant-ID": "tenant-a"},
        files={"file": ("sample.txt", b"Enterprise document parsing works.", "text/plain")},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["filename"] == "sample.txt"
    assert result["text"] == "Enterprise document parsing works."
    assert result["metadata"]["filename"] == "sample.txt"
    assert result["metadata"]["extra"]["extraction_status"] == "success"


def test_parse_preview_returns_pdf_tables_and_links(client: TestClient) -> None:
    pymupdf = pytest.importorskip("pymupdf")
    pdf = pymupdf.open()
    page = pdf.new_page()
    x_edges = [72, 280, 430]
    y_edges = [72, 104, 136, 168]
    for x in x_edges:
        page.draw_line((x, y_edges[0]), (x, y_edges[-1]))
    for y in y_edges:
        page.draw_line((x_edges[0], y), (x_edges[-1], y))
    for y, left, right in [
        (94, "Category", "Days"),
        (126, "Permanent", "24"),
        (158, "Contract", "12"),
    ]:
        page.insert_text((82, y), left)
        page.insert_text((290, y), right)
    page.insert_text((72, 210), "More policy information is available at the official website.")
    page.insert_link(
        {
            "kind": pymupdf.LINK_URI,
            "from": pymupdf.Rect(72, 215, 260, 230),
            "uri": "https://example.org/policy",
        }
    )
    content = pdf.tobytes()
    pdf.close()

    response = client.post(
        "/api/v1/ingestion/parse-preview",
        headers={"X-Tenant-ID": "tenant-a"},
        files={"file": ("policy.pdf", content, "application/pdf")},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["tables"][0]["headers"] == ["Category", "Days"]
    assert result["tables"][0]["rows"] == [["Permanent", "24"], ["Contract", "12"]]
    assert result["links"][0]["url"] == "https://example.org/policy"
    assert result["links"][0]["provenance"]["page_number"] == 1


def test_retry_requires_failed_job_and_is_tenant_scoped(client: TestClient) -> None:
    upload = client.post(
        "/api/v1/ingestion/upload",
        headers={"X-Tenant-ID": "tenant-a"},
        files={"file": ("retry.txt", b"retry me", "text/plain")},
    ).json()
    job_id = upload["job"]["id"]

    assert (
        client.post(
            f"/api/v1/ingestion/jobs/{job_id}/retry",
            headers={"X-Tenant-ID": "tenant-a"},
        ).status_code
        == 409
    )
    assert (
        client.get(
            f"/api/v1/ingestion/jobs/{job_id}", headers={"X-Tenant-ID": "tenant-b"}
        ).status_code
        == 404
    )

    engine = client.app.state.engine
    with Session(engine) as session:
        job = session.get(IngestionJob, job_id)
        document = session.get(Document, upload["document"]["id"])
        assert job is not None and document is not None
        job.status = "failed"
        job.error_message = "worker failed"
        document.status = "failed"
        session.commit()

    retried = client.post(
        f"/api/v1/ingestion/jobs/{job_id}/retry",
        headers={"X-Tenant-ID": "tenant-a"},
    )
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"
    assert retried.json()["attempt_count"] == 0
    assert retried.json()["error_message"] is None


def test_settings_accepts_standard_deployment_environment_names(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://api:secret@db/registry")
    monkeypatch.setenv("REDIS_URL", "redis://cache:6379/0")
    monkeypatch.setenv("MINIO_ROOT_USER", "storage-user")

    settings = Settings()

    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.redis_url == "redis://cache:6379/0"
    assert settings.minio_access_key == "storage-user"


def _storage_key_for(client: TestClient, document_id: str) -> str:
    with Session(client.app.state.engine) as session:
        document = session.get(Document, document_id)
        assert document is not None and document.storage_key is not None
        return document.storage_key

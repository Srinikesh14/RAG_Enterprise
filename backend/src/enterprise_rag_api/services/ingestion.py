"""Use cases for registering, scheduling, and managing ingestion resources."""

import hashlib
import ipaddress
import logging
import socket
from urllib.parse import urlparse
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from enterprise_rag_api.core.exceptions import ConflictError, NotFoundError
from enterprise_rag_api.db.models import (
    Document,
    DocumentVersion,
    IngestionJob,
    Source,
    utcnow,
)
from enterprise_rag_api.repositories.ingestion import IngestionRepository
from enterprise_rag_api.services.dispatch import JobDispatcher
from enterprise_rag_api.services.storage import ObjectStorage, new_object_key

logger = logging.getLogger(__name__)

_SIGNATURES = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "application/zip": (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"),
}

_EXTENSION_MIME_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".csv": "text/csv",
    ".json": "application/json",
    ".xml": "application/xml",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def _validate_ingest_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ConflictError("Only absolute HTTP(S) URLs are allowed")
    if parsed.username or parsed.password:
        raise ConflictError("URL credentials are not allowed")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, port)}
    except (socket.gaierror, ValueError) as exc:
        raise ConflictError("URL hostname could not be resolved") from exc
    if not addresses:
        raise ConflictError("URL hostname did not resolve")
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            raise ConflictError("Private and non-public network destinations are blocked")


def _validate_upload(filename: str, content_type: str | None, content: bytes) -> None:
    safe_filename = filename.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
    suffix = "." + safe_filename.rsplit(".", 1)[1] if "." in safe_filename else ""
    expected_mime = _EXTENSION_MIME_TYPES.get(suffix)
    if suffix and expected_mime:
        claimed = (content_type or "").split(";", 1)[0].strip().lower()
        if claimed and claimed not in {"application/octet-stream", expected_mime}:
            raise ConflictError(f"Filename extension {suffix} does not match MIME type {claimed}")

    signatures = _SIGNATURES.get(expected_mime or "")
    if signatures and not content.startswith(signatures):
        raise ConflictError("Uploaded file signature does not match its declared format")

    if suffix in {".docx", ".xlsx", ".pptx"}:
        if not content.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            raise ConflictError("Uploaded OOXML file is not a valid ZIP container")


class IngestionService:
    def __init__(
        self,
        session: Session,
        storage: ObjectStorage,
        dispatcher: JobDispatcher,
        max_upload_bytes: int = 50 * 1024 * 1024,
    ):
        self.session = session
        self.storage = storage
        self.dispatcher = dispatcher
        self.max_upload_bytes = max_upload_bytes
        self.repository = IngestionRepository(session)

    def create_source(
        self, tenant_id: str, actor: str, name: str, source_type: str, config: dict
    ) -> Source:
        self.repository.ensure_tenant(tenant_id)
        source = Source(
            tenant_id=tenant_id,
            name=name.strip(),
            source_type=source_type.strip().lower(),
            source_config=config,
        )
        self.session.add(source)
        self.session.flush()
        self.repository.add_audit(tenant_id, actor, "source.create", "source", source.id)
        self.session.commit()
        return source

    def upload(
        self,
        tenant_id: str,
        actor: str,
        filename: str,
        content_type: str | None,
        content: bytes,
        metadata: dict,
    ) -> tuple[Document, IngestionJob]:
        if len(content) > self.max_upload_bytes:
            raise ConflictError(f"Upload exceeds the {self.max_upload_bytes}-byte limit")
        if not content:
            raise ConflictError("Uploaded file is empty")
        _validate_upload(filename, content_type, content)
        self.repository.ensure_tenant(tenant_id)
        document_id = str(uuid4())
        key = new_object_key()
        checksum = hashlib.sha256(content).hexdigest()
        safe_filename = filename.replace("\\", "/").rsplit("/", 1)[-1].strip() or "upload"

        existing = self.session.scalar(
            select(Document).where(
                Document.tenant_id == tenant_id,
                Document.checksum == checksum,
                Document.deleted_at.is_(None),
            )
        )
        if existing is not None:
            existing_job = self.session.scalar(
                select(IngestionJob)
                .where(
                    IngestionJob.tenant_id == tenant_id,
                    IngestionJob.document_id == existing.id,
                )
                .order_by(IngestionJob.created_at.desc())
            )
            if existing_job is None:
                existing_job = IngestionJob(
                    tenant_id=tenant_id,
                    document_id=existing.id,
                    job_type="deduplicated_upload",
                    status="queued",
                    payload={
                        "filename": safe_filename,
                        "content_type": content_type,
                        "checksum": checksum,
                    },
                )
                self.session.add(existing_job)
            self.repository.add_audit(
                tenant_id,
                actor,
                "document.upload.deduplicated",
                "document",
                existing.id,
                {"checksum": checksum, "job_id": existing_job.id},
            )
            self.session.commit()
            return existing, existing_job

        document = Document(
            id=document_id,
            tenant_id=tenant_id,
            title=safe_filename,
            source_type="upload",
            metadata_=metadata,
            storage_key=key,
            checksum=checksum,
            status="queued",
        )
        job = IngestionJob(
            tenant_id=tenant_id,
            document_id=document_id,
            job_type="upload",
            status="queued",
            payload={"filename": safe_filename, "content_type": content_type},
        )
        self.storage.put(key, content, content_type)
        try:
            self.session.add_all([document, job])
            self.session.flush()
            self.session.add(
                DocumentVersion(
                    document_id=document.id,
                    version=1,
                    filename=safe_filename,
                    content_type=content_type,
                    size_bytes=len(content),
                    storage_key=key,
                    checksum=checksum,
                )
            )
            self.repository.add_audit(
                tenant_id, actor, "document.upload", "document", document.id, {"job_id": job.id}
            )
            self.session.commit()
        except Exception:
            self.session.rollback()
            self.storage.delete(key)
            raise
        self._dispatch(job, document)
        return document, job

    def ingest_url(
        self, tenant_id: str, actor: str, url: str, title: str | None, metadata: dict
    ) -> tuple[Document, IngestionJob]:
        _validate_ingest_url(url)
        self.repository.ensure_tenant(tenant_id)
        document = Document(
            tenant_id=tenant_id,
            title=(title or url).strip(),
            source_type="url",
            metadata_={**metadata, "url": url},
            status="queued",
        )
        self.session.add(document)
        self.session.flush()
        job = IngestionJob(
            tenant_id=tenant_id,
            document_id=document.id,
            job_type="url",
            status="queued",
            payload={"url": url},
        )
        self.session.add(job)
        self.session.flush()
        self.repository.add_audit(
            tenant_id, actor, "document.ingest_url", "document", document.id, {"job_id": job.id}
        )
        self.session.commit()
        self._dispatch(job, document)
        return document, job

    def trigger_sync(self, tenant_id: str, actor: str, source_id: str) -> IngestionJob:
        source = self.repository.get_source(tenant_id, source_id)
        if source is None:
            raise NotFoundError("Source not found")
        if not source.enabled:
            raise ConflictError("Source is disabled")
        job = IngestionJob(
            tenant_id=tenant_id,
            source_id=source.id,
            job_type="sync",
            status="queued",
            payload={"source_type": source.source_type, "config": source.source_config},
        )
        self.session.add(job)
        self.session.flush()
        self.repository.add_audit(
            tenant_id, actor, "source.sync", "source", source.id, {"job_id": job.id}
        )
        self.session.commit()
        self._dispatch(job)
        return job

    def get_job(self, tenant_id: str, job_id: str) -> IngestionJob:
        job = self.repository.get_job(tenant_id, job_id)
        if job is None:
            raise NotFoundError("Ingestion job not found")
        return job

    def retry(self, tenant_id: str, actor: str, job_id: str) -> IngestionJob:
        job = self.repository.get_job(tenant_id, job_id)
        if job is None:
            raise NotFoundError("Ingestion job not found")
        if job.status != "failed":
            raise ConflictError("Only failed ingestion jobs can be retried")
        job.status = "queued"
        job.attempt_count = 0
        job.error_message = None
        job.started_at = None
        job.completed_at = None
        job.updated_at = utcnow()
        document = (
            self.repository.get_document(tenant_id, job.document_id)
            if job.document_id is not None
            else None
        )
        if document is not None:
            document.status = "queued"
        self.repository.add_audit(tenant_id, actor, "job.retry", "ingestion_job", job.id)
        self.session.commit()
        self._dispatch(job, document)
        return job

    def update_metadata(
        self, tenant_id: str, actor: str, document_id: str, metadata: dict
    ) -> Document:
        document = self.repository.get_document(tenant_id, document_id)
        if document is None:
            raise NotFoundError("Document not found")
        document.metadata_ = {**(document.metadata_ or {}), **metadata}
        document.updated_at = utcnow()
        self.repository.add_audit(
            tenant_id,
            actor,
            "document.metadata.update",
            "document",
            document.id,
            {"updated_keys": sorted(metadata)},
        )
        self.session.commit()
        return document

    def delete_document(self, tenant_id: str, actor: str, document_id: str) -> None:
        document = self.repository.get_document(tenant_id, document_id)
        if document is None:
            raise NotFoundError("Document not found")
        version_keys = self.session.scalars(
            select(DocumentVersion.storage_key).where(DocumentVersion.document_id == document.id)
        )
        object_keys = {key for key in version_keys if key}
        if document.storage_key:
            object_keys.add(document.storage_key)
        for key in object_keys:
            self.storage.delete(key)
        document.deleted_at = utcnow()
        document.updated_at = document.deleted_at
        document.status = "deleted"
        active_jobs = self.session.scalars(
            select(IngestionJob).where(
                IngestionJob.tenant_id == tenant_id,
                IngestionJob.document_id == document.id,
                IngestionJob.status.in_(("queued", "processing")),
            )
        )
        for job in active_jobs:
            job.status = "cancelled"
            job.completed_at = document.deleted_at
        self.repository.add_audit(tenant_id, actor, "document.delete", "document", document.id)
        self.session.commit()

    def list_documents(self, tenant_id: str, limit: int, offset: int) -> tuple[list[Document], int]:
        self.repository.ensure_tenant(tenant_id)
        return self.repository.list_documents(tenant_id, limit, offset)

    def _dispatch(self, job: IngestionJob, document: Document | None = None) -> None:
        try:
            self.dispatcher.enqueue(job.id)
        except Exception:
            logger.exception("Could not enqueue ingestion job %s", job.id)
            job.status = "failed"
            job.error_message = "Unable to enqueue ingestion job"
            job.completed_at = utcnow()
            if document is not None:
                document.status = "failed"
            self.session.commit()

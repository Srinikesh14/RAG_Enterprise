"""Tenant-scoped HTTP routes for ingestion and document management."""

import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from enterprise_rag_api.api.dependencies import (
    get_actor_id,
    get_ingestion_service,
    get_tenant_id,
)
from enterprise_rag_api.schemas.ingestion import (
    DocumentListResponse,
    DocumentResponse,
    IngestionAcceptedResponse,
    IngestionJobResponse,
    MetadataUpdateRequest,
    SourceCreateRequest,
    SourceResponse,
    URLIngestionRequest,
)
from enterprise_rag_api.services.ingestion import IngestionService

router = APIRouter()

Tenant = Annotated[str, Depends(get_tenant_id)]
Actor = Annotated[str, Depends(get_actor_id)]
Service = Annotated[IngestionService, Depends(get_ingestion_service)]


@router.post("/ingestion/parse-preview")
async def parse_document_preview(
    file: Annotated[UploadFile, File()],
    tenant_id: Tenant,
) -> dict[str, Any]:
    """Synchronously parse an uploaded file for UI/testing without persisting it."""
    del tenant_id
    content = await file.read(100 * 1024 * 1024 + 1)
    if not content:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")
    if len(content) > 100 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Preview file exceeds 100 MB")

    suffix = Path(file.filename or "upload").suffix.lower()
    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
            temporary.write(content)
            temporary_path = temporary.name

        try:
            from enterprise_rag_ai.ingestion import DocumentParsingEngine
        except ImportError as exc:
            raise HTTPException(
                status_code=503,
                detail="Document parsing package is not installed in the API environment",
            ) from exc

        result = DocumentParsingEngine().parse(temporary_path)
        payload = result.model_dump(mode="json")
        payload["filename"] = file.filename or "upload"
        payload["metadata"]["filename"] = file.filename or "upload"
        return payload
    finally:
        if temporary_path:
            Path(temporary_path).unlink(missing_ok=True)


@router.post(
    "/ingestion/upload",
    response_model=IngestionAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    service: Service,
    tenant_id: Tenant,
    actor: Actor,
    file: Annotated[UploadFile, File()],
) -> IngestionAcceptedResponse:
    content = await file.read(service.max_upload_bytes + 1)
    if len(content) > service.max_upload_bytes:
        raise HTTPException(
            status_code=413, detail="Uploaded file exceeds the configured size limit"
        )
    if not content:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")
    document, job = await run_in_threadpool(
        service.upload,
        tenant_id,
        actor,
        file.filename or "upload",
        file.content_type,
        content,
        {},
    )
    return IngestionAcceptedResponse(
        document=DocumentResponse.model_validate(document),
        job=IngestionJobResponse.model_validate(job),
    )


@router.post(
    "/ingestion/url",
    response_model=IngestionAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def ingest_url(
    request: URLIngestionRequest,
    service: Service,
    tenant_id: Tenant,
    actor: Actor,
) -> IngestionAcceptedResponse:
    document, job = service.ingest_url(
        tenant_id=tenant_id,
        actor=actor,
        url=str(request.url),
        title=request.title,
        metadata=request.metadata,
    )
    return IngestionAcceptedResponse(
        document=DocumentResponse.model_validate(document),
        job=IngestionJobResponse.model_validate(job),
    )


@router.post("/sources", response_model=SourceResponse, status_code=status.HTTP_201_CREATED)
def create_source(
    request: SourceCreateRequest,
    service: Service,
    tenant_id: Tenant,
    actor: Actor,
) -> SourceResponse:
    source = service.create_source(
        tenant_id, actor, request.name, request.source_type, request.config
    )
    return SourceResponse.model_validate(source)


@router.post(
    "/sources/{source_id}/sync",
    response_model=IngestionJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_source_sync(
    source_id: str,
    service: Service,
    tenant_id: Tenant,
    actor: Actor,
) -> IngestionJobResponse:
    job = service.trigger_sync(tenant_id, actor, source_id)
    return IngestionJobResponse.model_validate(job)


@router.get("/ingestion/jobs/{job_id}", response_model=IngestionJobResponse)
def get_job_status(job_id: str, service: Service, tenant_id: Tenant) -> IngestionJobResponse:
    return IngestionJobResponse.model_validate(service.get_job(tenant_id, job_id))


@router.post(
    "/ingestion/jobs/{job_id}/retry",
    response_model=IngestionJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_job(
    job_id: str, service: Service, tenant_id: Tenant, actor: Actor
) -> IngestionJobResponse:
    return IngestionJobResponse.model_validate(service.retry(tenant_id, actor, job_id))


@router.patch("/documents/{document_id}/metadata", response_model=DocumentResponse)
def update_document_metadata(
    document_id: str,
    request: MetadataUpdateRequest,
    service: Service,
    tenant_id: Tenant,
    actor: Actor,
) -> DocumentResponse:
    document = service.update_metadata(tenant_id, actor, document_id, request.metadata)
    return DocumentResponse.model_validate(document)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: str, service: Service, tenant_id: Tenant, actor: Actor
) -> Response:
    service.delete_document(tenant_id, actor, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/documents", response_model=DocumentListResponse)
def list_documents(
    service: Service,
    tenant_id: Tenant,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DocumentListResponse:
    documents, total = service.list_documents(tenant_id, limit, offset)
    return DocumentListResponse(
        items=[DocumentResponse.model_validate(item) for item in documents],
        total=total,
        limit=limit,
        offset=offset,
    )

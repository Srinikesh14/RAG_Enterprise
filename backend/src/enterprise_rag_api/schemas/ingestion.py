"""Request and response models for ingestion and registry APIs."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SourceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    source_type: str = Field(min_length=1, max_length=64)
    config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name", "source_type")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Value must not be blank")
        return normalized


class URLIngestionRequest(BaseModel):
    url: HttpUrl
    title: str | None = Field(default=None, min_length=1, max_length=512)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Title must not be blank")
        return normalized


class MetadataUpdateRequest(BaseModel):
    metadata: dict[str, Any]


class SourceResponse(APIModel):
    id: str
    name: str
    source_type: str
    config: dict[str, Any] = Field(validation_alias="source_config")
    enabled: bool
    last_synced_at: datetime | None
    created_at: datetime


class DocumentResponse(APIModel):
    id: str
    source_id: str | None
    title: str
    source_type: str
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    status: str
    checksum: str | None
    created_at: datetime
    updated_at: datetime


class IngestionJobResponse(APIModel):
    id: str
    document_id: str | None
    source_id: str | None
    job_type: str
    status: str
    attempt_count: int
    max_attempts: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class IngestionAcceptedResponse(BaseModel):
    document: DocumentResponse | None = None
    job: IngestionJobResponse


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int

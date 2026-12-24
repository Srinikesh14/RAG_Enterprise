"""Canonical ingestion models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class DocumentKind(str, Enum):
    DOCUMENT = "document"
    TEXT = "text"
    TABLE = "table"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    STRUCTURED = "structured"
    LINK = "link"


class DocumentMetadata(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    source: str = ""
    filename: str | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    title: str | None = None
    language: str | None = None
    tags: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    modified_at: datetime | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class ContentItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    element_id: str = Field(default_factory=lambda: str(uuid4()))
    document_id: str | None = None
    tenant_id: str | None = None
    parent_element_id: str | None = None
    section_id: str | None = None
    source_location: str | None = None
    kind: DocumentKind = DocumentKind.TEXT
    page_number: int | None = None
    section: str | None = None
    extraction_method: str | None = None
    extraction_confidence: float | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    provenance: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TextContent(ContentItem):
    kind: DocumentKind = DocumentKind.TEXT
    text: str = ""


class TableContent(ContentItem):
    kind: DocumentKind = DocumentKind.TABLE
    name: str | None = None
    headers: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)


class LinkContent(ContentItem):
    kind: DocumentKind = DocumentKind.LINK
    text: str = ""
    url: str
    title: str | None = None


class ImageContent(ContentItem):
    kind: DocumentKind = DocumentKind.IMAGE
    path: str | None = None
    alt_text: str = ""
    width: int | None = None
    height: int | None = None
    format: str | None = None


class AudioContent(ContentItem):
    kind: DocumentKind = DocumentKind.AUDIO
    path: str | None = None
    duration_seconds: float | None = None
    transcript: str = ""


class VideoContent(ContentItem):
    kind: DocumentKind = DocumentKind.VIDEO
    path: str | None = None
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    transcript: str = ""


class StructuredContent(ContentItem):
    kind: DocumentKind = DocumentKind.STRUCTURED
    data: Any = None


class Document(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    schema_version: str = "1.0"
    id: str = Field(default_factory=lambda: str(uuid4()))
    kind: DocumentKind = DocumentKind.DOCUMENT
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
    content: list[ContentItem] = Field(default_factory=list)
    text: str = ""
    tables: list[TableContent] = Field(default_factory=list)
    links: list[LinkContent] = Field(default_factory=list)
    images: list[ImageContent] = Field(default_factory=list)
    audio: list[AudioContent] = Field(default_factory=list)
    videos: list[VideoContent] = Field(default_factory=list)
    structured: list[StructuredContent] = Field(default_factory=list)

    def add_text(self, text: str, **metadata: Any) -> TextContent:
        item = TextContent(
            text=text,
            document_id=self.id,
            provenance={
                "document": self.metadata.source,
                "filename": self.metadata.filename,
            },
            metadata=metadata,
        )
        self.content.append(item)
        if text and not self.text:
            self.text = text
        elif text:
            self.text = f"{self.text}\n{text}"
        return item

    def add_link(
        self,
        text: str,
        url: str,
        *,
        extraction_method: str | None = None,
        provenance: dict[str, Any] | None = None,
        **metadata: Any,
    ) -> LinkContent:
        item = LinkContent(
            text=text,
            url=url,
            document_id=self.id,
            extraction_method=extraction_method,
            provenance={
                "document": self.metadata.source,
                "filename": self.metadata.filename,
                **(provenance or {}),
            },
            metadata=metadata,
        )
        self.links.append(item)
        self.content.append(item)
        return item


# Common singular aliases used by integrations.
IngestionDocument = Document
DocumentText = TextContent

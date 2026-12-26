"""Document intelligence and structural representation for Module 5."""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .models import ContentItem, Document, DocumentKind, TableContent, TextContent

logger = logging.getLogger(__name__)


class RelationshipType(str, Enum):
    PARENT_OF = "PARENT_OF"
    CHILD_OF = "CHILD_OF"
    REFERENCES = "REFERENCES"
    RELATED_TO = "RELATED_TO"
    PRECEDES = "PRECEDES"
    FOLLOWS = "FOLLOWS"
    DESCRIBES = "DESCRIBES"
    VERSION_OF = "VERSION_OF"
    CONTAINS = "CONTAINS"


class ElementMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    document_id: str
    tenant_id: str | None = None
    source_id: str | None = None
    section_id: str | None = None
    parent_section_id: str | None = None
    heading: str | None = None
    heading_level: int | None = None
    section_path: list[str] = Field(default_factory=list)
    page_number: int | None = None
    element_type: str
    element_order: int
    source_file: str | None = None
    document_version: str | int | None = None
    ingestion_timestamp: datetime
    extraction_method: str | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)
    access_control: dict[str, Any] = Field(default_factory=dict)


class StructuralElement(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(default_factory=lambda: str(uuid4()))
    source_element_id: str | None = None
    element_type: str
    text: str = ""
    table: dict[str, Any] | None = None
    image: dict[str, Any] | None = None
    metadata: ElementMetadata
    preceding_element_id: str | None = None
    succeeding_element_id: str | None = None
    cross_references: list[str] = Field(default_factory=list)
    unresolved_references: list[str] = Field(default_factory=list)


class DocumentSection(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(default_factory=lambda: str(uuid4()))
    heading: str
    heading_level: int
    parent_id: str | None = None
    child_ids: list[str] = Field(default_factory=list)
    element_ids: list[str] = Field(default_factory=list)
    section_path: list[str] = Field(default_factory=list)
    order: int
    page_number: int | None = None


class DocumentRelationship(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(default_factory=lambda: str(uuid4()))
    source_id: str
    target_id: str
    relationship_type: RelationshipType
    confidence: float = 1.0
    resolved: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class StructuralChunk(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(default_factory=lambda: str(uuid4()))
    chunk_type: str = "child"
    text: str
    document_id: str
    tenant_id: str | None = None
    section_id: str | None = None
    parent_chunk_id: str | None = None
    child_chunk_ids: list[str] = Field(default_factory=list)
    element_ids: list[str] = Field(default_factory=list)
    source_element_ids: list[str] = Field(default_factory=list)
    section_path: list[str] = Field(default_factory=list)
    page_numbers: list[int] = Field(default_factory=list)
    document_version: str | int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProcessingError(BaseModel):
    element_id: str | None = None
    error_type: str
    message: str
    retryable: bool = False


class ProcessingMetrics(BaseModel):
    documents_processed: int = 1
    sections_detected: int = 0
    elements_classified: int = 0
    chunks_generated: int = 0
    tables_processed: int = 0
    unresolved_references: int = 0
    validation_failures: int = 0
    processing_duration_seconds: float = 0.0


class StructuredDocument(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    document_id: str
    tenant_id: str | None = None
    source_id: str | None = None
    document_version: str | int | None = None
    title: str | None = None
    source_file: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    sections: list[DocumentSection] = Field(default_factory=list)
    elements: list[StructuralElement] = Field(default_factory=list)
    relationships: list[DocumentRelationship] = Field(default_factory=list)
    chunks: list[StructuralChunk] = Field(default_factory=list)
    errors: list[ProcessingError] = Field(default_factory=list)
    metrics: ProcessingMetrics = Field(default_factory=ProcessingMetrics)


@dataclass(frozen=True)
class IntelligenceConfig:
    parent_chunk_chars: int = 2400
    child_chunk_chars: int = 900
    chunk_overlap_chars: int = 120
    max_hierarchy_depth: int = 12
    heading_detection_threshold: float = 0.65
    preserve_context: bool = True
    detect_ambiguous_references: bool = True
    supported_element_types: tuple[str, ...] = (
        "title",
        "heading",
        "paragraph",
        "list",
        "table",
        "image",
        "caption",
        "header",
        "footer",
        "link",
        "structured",
    )

    @classmethod
    def from_environment(cls) -> IntelligenceConfig:
        def _int(name: str, default: int) -> int:
            return max(1, int(os.getenv(name, str(default))))

        return cls(
            parent_chunk_chars=_int("RAG_PARENT_CHUNK_CHARS", 2400),
            child_chunk_chars=_int("RAG_CHILD_CHUNK_CHARS", 900),
            chunk_overlap_chars=max(
                0, int(os.getenv("RAG_CHUNK_OVERLAP_CHARS", "120"))
            ),
            max_hierarchy_depth=_int("RAG_MAX_HIERARCHY_DEPTH", 12),
            heading_detection_threshold=float(
                os.getenv("RAG_HEADING_DETECTION_THRESHOLD", "0.65")
            ),
            preserve_context=os.getenv("RAG_PRESERVE_CONTEXT", "true").lower()
            in {"1", "true", "yes"},
            detect_ambiguous_references=os.getenv(
                "RAG_DETECT_AMBIGUOUS_REFERENCES", "true"
            ).lower()
            in {"1", "true", "yes"},
        )


class DocumentIntelligenceEngine:
    """Transform canonical parsed content into a validated structural representation."""

    def __init__(self, config: IntelligenceConfig | None = None) -> None:
        self.config = config or IntelligenceConfig.from_environment()

    def process(self, document: Document) -> StructuredDocument:
        return self.transform(document)

    def transform(self, document: Document) -> StructuredDocument:
        return self.analyze(document)

    def analyze(self, document: Document) -> StructuredDocument:
        started = time.monotonic()
        extra = document.metadata.extra if document.metadata.extra else {}
        tenant_id = extra.get("tenant_id") or getattr(document, "tenant_id", None)
        source_id = extra.get("source_id")
        document_version = extra.get("document_version") or extra.get("version")
        ingestion_timestamp = datetime.now(UTC)
        source_file = document.metadata.filename or document.metadata.source or None

        result = StructuredDocument(
            document_id=document.id,
            tenant_id=tenant_id,
            source_id=source_id,
            document_version=document_version,
            title=document.metadata.title,
            source_file=source_file,
            metadata={
                "source_file": source_file,
                "document_version": document_version,
                "ingestion_timestamp": ingestion_timestamp.isoformat(),
                "access_control": extra.get("access_control", {}),
                "preserved_source_metadata": extra,
            },
        )

        root = DocumentSection(
            heading=document.metadata.title or "Document",
            heading_level=0,
            parent_id=None,
            section_path=[],
            order=0,
        )
        result.sections.append(root)
        section_stack: list[DocumentSection] = [root]
        previous: StructuralElement | None = None

        content = self._ordered_content(document)
        if not content and document.text.strip():
            content = [self._synthetic_text(document, document.text)]

        for element_order, source_item in enumerate(content, start=1):
            try:
                if not isinstance(source_item, ContentItem):
                    raise TypeError(
                        f"Expected ContentItem, received {source_item.__class__.__name__}"
                    )
                element_type = self._element_type(source_item)
                text = self._element_text(source_item)
                heading_value = self._heading_text(source_item, text)
                heading_level = self._heading_level(source_item, text)

                if heading_value and heading_level is not None:
                    section = self._create_section(
                        result, section_stack, heading_value, heading_level,
                        source_item, document, ingestion_timestamp,
                    )
                    if self._depth(section_stack) >= self.config.max_hierarchy_depth:
                        section = section_stack[-1]
                    section.element_ids.append(
                        ""  # Replaced below for heading element itself.
                    )
                else:
                    section = section_stack[-1]

                element = self._make_element(
                    document=document,
                    source_item=source_item,
                    text=text,
                    element_type=(
                        "heading" if heading_value and heading_level is not None
                        else element_type
                    ),
                    element_order=element_order,
                    section=section,
                    ingestion_timestamp=ingestion_timestamp,
                )
                if previous is not None:
                    previous.succeeding_element_id = element.id
                    element.preceding_element_id = previous.id
                self._attach_references(element, text, heading_value)
                result.elements.append(element)
                section.element_ids = [value for value in section.element_ids if value]
                section.element_ids.append(element.id)

                if heading_value and heading_level is not None:
                    section.element_ids = [element.id]

                previous = element
                if element_type == "table":
                    result.metrics.tables_processed += 1
                result.metrics.elements_classified += 1
            except Exception as exc:  # noqa: BLE001
                result.metrics.validation_failures += 1
                result.errors.append(
                    ProcessingError(
                        element_id=getattr(source_item, "element_id", None),
                        error_type=exc.__class__.__name__,
                        message=f"Malformed parser element skipped: {exc}",
                    )
                )

        self._add_sequential_relationships(result)
        self._add_structural_relationships(result)
        self._add_cross_reference_relationships(result)
        self._build_chunks(result)

        result.metrics.sections_detected = len(result.sections)
        result.metrics.chunks_generated = len(result.chunks)
        result.metrics.unresolved_references = sum(
            len(element.unresolved_references) for element in result.elements
        )
        result.metrics.processing_duration_seconds = round(
            time.monotonic() - started, 6
        )

        document.metadata.extra["module5_structural_document"] = result.model_dump(
            mode="json"
        )
        document.structured.append(
            self._structured_output(result)
        )
        logger.info(
            "Module 5 document structured",
            extra={
                "document_id": document.id,
                "tenant_id": tenant_id,
                "sections_detected": result.metrics.sections_detected,
                "elements_classified": result.metrics.elements_classified,
                "chunks_generated": result.metrics.chunks_generated,
                "tables_processed": result.metrics.tables_processed,
                "unresolved_references": result.metrics.unresolved_references,
                "processing_duration_seconds": result.metrics.processing_duration_seconds,
            },
        )
        return result

    def build(self, document: Document) -> StructuredDocument:
        return self.process(document)

    def process_document(self, document: Document) -> Document:
        self.process(document)
        return document

    def _ordered_content(self, document: Document) -> list[ContentItem]:
        """Use parser content order while avoiding duplicate table/image objects."""
        content: list[ContentItem] = []
        seen: set[str] = set()
        for item in document.content:
            item_id = getattr(item, "element_id", None)
            if item_id and item_id in seen:
                continue
            if item_id:
                seen.add(item_id)
            content.append(item)
        if content:
            return content

        extras: list[ContentItem] = []
        extras.extend(document.tables)
        extras.extend(document.images)
        extras.extend(document.structured)
        return extras

    def _synthetic_text(self, document: Document, text: str) -> TextContent:
        return TextContent(
            text=text,
            document_id=document.id,
            tenant_id=document.metadata.extra.get("tenant_id"),
            extraction_method="document.text",
        )

    def _element_type(self, item: Any) -> str:
        kind = getattr(item, "kind", None)
        kind_value = getattr(kind, "value", kind)
        if kind_value == "table":
            return "table"
        if kind_value == "image":
            return "image"
        if kind_value == "link":
            return "link"
        if kind_value == "structured":
            return "structured"
        section = str(getattr(item, "section", "") or "").lower()
        if section.startswith("h") and section[1:].isdigit():
            return "heading"
        metadata = getattr(item, "metadata", {}) or {}
        if isinstance(metadata, dict) and metadata.get("heading"):
            return "heading"
        return "paragraph"

    def _element_text(self, item: Any) -> str:
        if isinstance(item, TableContent):
            return self._table_text(item)
        if getattr(item, "text", None):
            return str(item.text).strip()
        if getattr(item, "alt_text", None):
            return str(item.alt_text).strip()
        data = getattr(item, "data", None)
        if data is not None:
            return str(data)
        transcript = getattr(item, "transcript", None)
        return str(transcript).strip() if transcript else ""

    def _table_text(self, table: TableContent) -> str:
        lines: list[str] = []
        if table.name:
            lines.append(table.name)
        if table.headers:
            lines.append(" | ".join(str(value) for value in table.headers))
        for row in table.rows:
            lines.append(" | ".join(str(value) for value in row))
        return "\n".join(lines)

    def _heading_text(self, item: Any, text: str) -> str | None:
        metadata = getattr(item, "metadata", {}) or {}
        if isinstance(metadata, dict) and metadata.get("heading"):
            return text.splitlines()[0].strip() if text else None
        section = str(getattr(item, "section", "") or "")
        if section.startswith("h") and section[1:].isdigit():
            return text.splitlines()[0].strip() if text else None
        style = metadata.get("style") if isinstance(metadata, dict) else None
        if style and str(style).lower().startswith("heading"):
            return text.splitlines()[0].strip() if text else None

        if text.startswith("#"):
            match = re.match(r"^(#{1,6})\s+(.+)$", text.strip())
            if match:
                return match.group(2).strip()

        first = text.splitlines()[0].strip() if text else ""
        if not first or len(first) > 160:
            return None
        numbered = re.match(
            r"^(?P<number>(?:\d+(?:\.\d+)*)"
            r"|(?:[A-Z](?:\.\d+)*))\s*[.)-]?\s+(?P<title>\S.+)$",
            first,
        )
        if numbered:
            return first
        if len(first.split()) <= 12 and first.upper() == first and any(
            character.isalpha() for character in first
        ):
            return first
        return None

    def _heading_level(self, item: Any, text: str) -> int | None:
        section = str(getattr(item, "section", "") or "").lower()
        if section.startswith("h") and section[1:].isdigit():
            level = int(section[1:])
            return min(level, self.config.max_hierarchy_depth)

        markdown = re.match(r"^(#{1,6})\s+", text.strip())
        if markdown:
            return min(len(markdown.group(1)), self.config.max_hierarchy_depth)

        metadata = getattr(item, "metadata", {}) or {}
        style = metadata.get("style") if isinstance(metadata, dict) else None
        if style:
            match = re.search(r"(\d)", str(style))
            if match:
                return min(int(match.group(1)), self.config.max_hierarchy_depth)

        first = text.splitlines()[0].strip() if text else ""
        numbered = re.match(r"^(\d+(?:\.\d+)*)\s*[.)-]?\s+", first)
        if numbered:
            count = numbered.group(1).count(".") + 1
            return min(count, self.config.max_hierarchy_depth)
        alphabetic = re.match(r"^([A-Z])(?:\.\d+)*\s*[.)-]?\s+", first)
        if alphabetic:
            return 1
        if first and len(first.split()) <= 12 and first.upper() == first:
            return 1
        return None

    def _create_section(
        self,
        result: StructuredDocument,
        stack: list[DocumentSection],
        heading: str,
        level: int,
        item: Any,
        document: Document,
        timestamp: datetime,
    ) -> DocumentSection:
        while len(stack) > 1 and stack[-1].heading_level >= level:
            stack.pop()
        parent = stack[-1]
        clean_heading = re.sub(r"^#{1,6}\s+", "", heading).strip()
        path = [*parent.section_path, clean_heading] if parent.heading_level != 0 else [clean_heading]
        section = DocumentSection(
            heading=clean_heading,
            heading_level=level,
            parent_id=None if parent.heading_level == 0 else parent.id,
            section_path=path,
            order=len(result.sections),
            page_number=getattr(item, "page_number", None),
        )
        result.sections.append(section)
        if parent.heading_level == 0:
            parent.child_ids.append(section.id)
        else:
            parent.child_ids.append(section.id)
        stack.append(section)

        if section.parent_id:
            result.relationships.append(
                DocumentRelationship(
                    source_id=section.parent_id,
                    target_id=section.id,
                    relationship_type=RelationshipType.PARENT_OF,
                )
            )
            result.relationships.append(
                DocumentRelationship(
                    source_id=section.id,
                    target_id=section.parent_id,
                    relationship_type=RelationshipType.CHILD_OF,
                )
            )
        return section

    def _make_element(
        self,
        *,
        document: Document,
        source_item: Any,
        text: str,
        element_type: str,
        element_order: int,
        section: DocumentSection,
        ingestion_timestamp: datetime,
    ) -> StructuralElement:
        extra = document.metadata.extra or {}
        source_provenance = getattr(source_item, "provenance", {}) or {}
        source_metadata = getattr(source_item, "metadata", {}) or {}
        if not isinstance(source_metadata, dict):
            source_metadata = {}
        if not isinstance(source_provenance, dict):
            source_provenance = {}

        table_data = None
        if isinstance(source_item, TableContent):
            table_data = {
                "name": source_item.name,
                "headers": source_item.headers,
                "rows": source_item.rows,
                "extraction_method": source_item.extraction_method,
                "provenance": source_provenance,
                "metadata": source_metadata,
            }

        image_data = None
        if getattr(source_item, "kind", None) == DocumentKind.IMAGE:
            image_data = {
                "path": getattr(source_item, "path", None),
                "alt_text": getattr(source_item, "alt_text", ""),
                "width": getattr(source_item, "width", None),
                "height": getattr(source_item, "height", None),
                "format": getattr(source_item, "format", None),
            }

        metadata = ElementMetadata(
            document_id=document.id,
            tenant_id=extra.get("tenant_id") or getattr(document, "tenant_id", None),
            source_id=extra.get("source_id"),
            section_id=section.id,
            parent_section_id=section.parent_id,
            heading=section.heading,
            heading_level=section.heading_level,
            section_path=list(section.section_path),
            page_number=getattr(source_item, "page_number", None),
            element_type=element_type,
            element_order=element_order,
            source_file=document.metadata.filename or document.metadata.source,
            document_version=extra.get("document_version") or extra.get("version"),
            ingestion_timestamp=ingestion_timestamp,
            extraction_method=getattr(source_item, "extraction_method", None),
            provenance={
                **source_provenance,
                "source_element_id": getattr(source_item, "element_id", None),
            },
            access_control=extra.get("access_control", {}),
            source_metadata=dict(source_metadata),
        )
        return StructuralElement(
            source_element_id=getattr(source_item, "element_id", None),
            element_type=element_type,
            text=text,
            table=table_data,
            image=image_data,
            metadata=metadata,
        )

    def _attach_references(
        self, element: StructuralElement, text: str, heading: str | None
    ) -> None:
        if not self.config.detect_ambiguous_references:
            return
        unresolved_patterns = (
            r"\bAs mentioned above\b",
            r"\bthese employees\b",
            r"\bthe aforementioned policy\b",
        )
        if heading:
            return
        for pattern in unresolved_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                element.unresolved_references.append(
                    re.search(pattern, text, re.IGNORECASE).group(0)
                )

        for match in re.finditer(
            r"\b(?:refer(?:ence)?\s+to\s+|see\s+)Section\s+([0-9]+(?:\.[0-9]+)*)",
            text,
            re.IGNORECASE,
        ):
            element.cross_references.append(match.group(1))

    def _add_sequential_relationships(self, result: StructuredDocument) -> None:
        for index, element in enumerate(result.elements):
            if index == 0:
                continue
            previous = result.elements[index - 1]
            result.relationships.append(
                DocumentRelationship(
                    source_id=previous.id,
                    target_id=element.id,
                    relationship_type=RelationshipType.PRECEDES,
                )
            )
            result.relationships.append(
                DocumentRelationship(
                    source_id=element.id,
                    target_id=previous.id,
                    relationship_type=RelationshipType.FOLLOWS,
                )
            )

    def _add_structural_relationships(self, result: StructuredDocument) -> None:
        element_by_id = {element.id: element for element in result.elements}
        for section in result.sections:
            for element_id in section.element_ids:
                element = element_by_id.get(element_id)
                if element is None:
                    continue
                result.relationships.append(
                    DocumentRelationship(
                        source_id=section.id,
                        target_id=element_id,
                        relationship_type=RelationshipType.CONTAINS,
                    )
                )
            for child_id in section.child_ids:
                result.relationships.append(
                    DocumentRelationship(
                        source_id=section.id,
                        target_id=child_id,
                        relationship_type=RelationshipType.PARENT_OF,
                    )
                )

        for index, element in enumerate(result.elements):
            if element.element_type != "image":
                continue
            candidates = (
                result.elements[max(0, index - 1):index]
                + result.elements[index + 1:index + 2]
            )
            for candidate in candidates:
                caption = re.search(
                    r"\b(?:figure|image)\b|\bcaption\b",
                    candidate.text,
                    re.IGNORECASE,
                )
                if caption:
                    result.relationships.append(
                        DocumentRelationship(
                            source_id=candidate.id,
                            target_id=element.id,
                            relationship_type=RelationshipType.DESCRIBES,
                        )
                    )

            for candidate in result.elements[max(0, index - 2):index]:
                if candidate.element_type == "paragraph":
                    result.relationships.append(
                        DocumentRelationship(
                            source_id=candidate.id,
                            target_id=element.id,
                            relationship_type=RelationshipType.RELATED_TO,
                            confidence=0.55,
                        )
                    )

    def _add_cross_reference_relationships(self, result: StructuredDocument) -> None:
        section_numbers: dict[str, str] = {}
        for section in result.sections:
            section_numbers[section.heading.strip()] = section.id
            numbered = re.match(r"^(\d+(?:\.\d+)*)", section.heading)
            if numbered:
                section_numbers[numbered.group(1)] = section.id
            section_numbers[".".join(section.section_path)] = section.id
        for element in result.elements:
            for reference in element.cross_references:
                target = section_numbers.get(reference)
                if target is None:
                    element.unresolved_references.append(f"Section {reference}")
                    result.relationships.append(
                        DocumentRelationship(
                            source_id=element.id,
                            target_id=f"unresolved:Section:{reference}",
                            relationship_type=RelationshipType.REFERENCES,
                            resolved=False,
                            metadata={"reference": reference},
                        )
                    )
                    continue
                result.relationships.append(
                    DocumentRelationship(
                        source_id=element.id,
                        target_id=target,
                        relationship_type=RelationshipType.REFERENCES,
                        metadata={"reference": reference},
                    )
                )

    def _depth(self, stack: list[DocumentSection]) -> int:
        return len(stack)

    def _build_chunks(self, result: StructuredDocument) -> None:
        element_by_id = {element.id: element for element in result.elements}
        for section in result.sections:
            section_elements = [
                element_by_id[element_id]
                for element_id in section.element_ids
                if element_id in element_by_id
            ]
            if not section_elements:
                continue

            parent_text = self._join_elements(section_elements)
            parent_text = parent_text[: self.config.parent_chunk_chars].strip()
            if not parent_text:
                continue
            parent = StructuralChunk(
                chunk_type="parent",
                text=parent_text,
                document_id=result.document_id,
                tenant_id=result.tenant_id,
                section_id=section.id,
                element_ids=[element.id for element in section_elements],
                source_element_ids=[
                    element.source_element_id
                    for element in section_elements
                    if element.source_element_id
                ],
                section_path=list(section.section_path),
                page_numbers=self._page_numbers(section_elements),
                document_version=result.document_version,
                metadata={
                    "heading": section.heading,
                    "heading_level": section.heading_level,
                },
            )
            result.chunks.append(parent)

            child_texts = self._split_semantic(
                section_elements,
                self.config.child_chunk_chars,
                self.config.chunk_overlap_chars,
            )
            for child_text, child_element_ids in child_texts:
                child = StructuralChunk(
                    chunk_type="child",
                    text=child_text,
                    document_id=result.document_id,
                    tenant_id=result.tenant_id,
                    section_id=section.id,
                    parent_chunk_id=parent.id,
                    element_ids=child_element_ids,
                    source_element_ids=[
                        element_by_id[element_id].source_element_id
                        for element_id in child_element_ids
                        if element_by_id[element_id].source_element_id
                    ],
                    section_path=list(section.section_path),
                    page_numbers=self._page_numbers(
                        [element_by_id[element_id] for element_id in child_element_ids]
                    ),
                    document_version=result.document_version,
                )
                parent.child_chunk_ids.append(child.id)
                result.chunks.append(child)

    def _join_elements(self, elements: Iterable[StructuralElement]) -> str:
        return "\n\n".join(element.text.strip() for element in elements if element.text.strip())

    def _split_semantic(
        self,
        elements: list[StructuralElement],
        limit: int,
        overlap: int,
    ) -> list[tuple[str, list[str]]]:
        chunks: list[tuple[str, list[str]]] = []
        current: list[str] = []
        current_ids: list[str] = []

        for element in elements:
            text = element.text.strip()
            if not text:
                continue
            if current and sum(len(value) for value in current) + len(text) + 2 > limit:
                chunk_text = "\n\n".join(current)
                chunks.append((chunk_text, list(current_ids)))
                if overlap > 0 and current:
                    overlap_text = chunk_text[-overlap:]
                    boundary = overlap_text.find("\n")
                    if boundary >= 0:
                        overlap_text = overlap_text[boundary + 1 :]
                    current = [overlap_text] if overlap_text else []
                    current_ids = list(current_ids[-1:]) if current_ids else []
                else:
                    current = []
                    current_ids = []
            if len(text) > limit:
                for start in range(0, len(text), max(1, limit - overlap)):
                    piece = text[start:start + limit]
                    end = piece.rfind(". ")
                    if end > limit // 2:
                        piece = piece[:end + 1]
                    chunks.append((piece.strip(), [element.id]))
                    if start + limit >= len(text):
                        break
                continue
            current.append(text)
            current_ids.append(element.id)

        if current:
            chunks.append(("\n\n".join(current), list(current_ids)))
        return chunks

    def _page_numbers(self, elements: list[StructuralElement]) -> list[int]:
        return list(
            dict.fromkeys(
                element.metadata.page_number
                for element in elements
                if element.metadata.page_number is not None
            )
        )

    def _structured_output(self, result: StructuredDocument) -> Any:
        from .models import StructuredContent

        return StructuredContent(
            data=result.model_dump(mode="json"),
            document_id=result.document_id,
            tenant_id=result.tenant_id,
            section="module5.document_intelligence",
            extraction_method="DocumentIntelligenceEngine",
            provenance={
                "document": result.source_file,
                "document_version": result.document_version,
            },
            metadata={
                "schema_version": result.schema_version,
                "section_count": len(result.sections),
                "chunk_count": len(result.chunks),
            },
        )


def structure_document(document: Document, config: IntelligenceConfig | None = None) -> StructuredDocument:
    return DocumentIntelligenceEngine(config).process(document)


def analyze_document_intelligence(
    document: Document, config: IntelligenceConfig | None = None
) -> StructuredDocument:
    return structure_document(document, config)

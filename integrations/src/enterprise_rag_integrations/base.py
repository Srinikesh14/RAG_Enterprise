"""Shared connector contracts and document representation."""

from __future__ import annotations

import hashlib
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """A source-neutral document returned by a connector."""

    source_id: str
    uri: str
    content: str
    title: str = ""
    modified_at: str | None = None
    checksum: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise ValueError("source_id must not be empty")
        if not self.uri.strip():
            raise ValueError("uri must not be empty")
        if not self.checksum:
            digest = hashlib.sha256(self.content.encode("utf-8")).hexdigest()
            object.__setattr__(self, "checksum", digest)


class Connector(ABC):
    """Interface implemented by source adapters."""

    name: str
    live_status = (
        "mocked-live limitation: connector path is implemented; external credentials and "
        "service behavior are unverified"
    )

    @abstractmethod
    def fetch(self) -> list[SourceDocument]:
        """Return source documents without persisting or processing them."""


def required_env(name: str) -> str:
    """Read a required secret or connection setting from the environment."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Required environment variable {name} is not set")
    return value


def document_from_mapping(
    item: dict[str, Any],
    *,
    source_id: str,
    uri: str,
    content: str,
    title: str = "",
    modified_at: str | None = None,
) -> SourceDocument:
    """Build a normalized document while retaining source-specific metadata."""
    return SourceDocument(
        source_id=str(source_id),
        uri=str(uri),
        content=str(content),
        title=str(title),
        modified_at=str(modified_at) if modified_at is not None else None,
        metadata={key: value for key, value in item.items() if key not in {"content"}},
    )


def isoformat(value: datetime | str | None) -> str | None:
    """Normalize timestamps supplied by connector clients."""
    if isinstance(value, datetime):
        return value.isoformat()
    return value

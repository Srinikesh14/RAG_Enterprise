"""Local filesystem connector."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from enterprise_rag_integrations.base import Connector, SourceDocument


class LocalFilesystemConnector(Connector):
    """Read UTF-8 files below a configured root directory."""

    name = "filesystem"
    live_status = "local-only; no external service"

    def __init__(
        self,
        root: str | Path,
        *,
        extensions: Iterable[str] = (".txt", ".md", ".html", ".csv", ".json"),
        recursive: bool = True,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise ValueError(f"Filesystem connector root is not a directory: {self.root}")
        self.extensions = {extension.lower() for extension in extensions}
        self.recursive = recursive

    def fetch(self) -> list[SourceDocument]:
        candidates = self.root.rglob("*") if self.recursive else self.root.glob("*")
        documents: list[SourceDocument] = []
        for path in sorted(candidates):
            if not path.is_file() or path.suffix.lower() not in self.extensions:
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(self.root):
                continue
            content = resolved.read_text(encoding="utf-8")
            stat = resolved.stat()
            relative = resolved.relative_to(self.root).as_posix()
            documents.append(
                SourceDocument(
                    source_id=relative,
                    uri=resolved.as_uri(),
                    title=resolved.name,
                    content=content,
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                    metadata={"size_bytes": stat.st_size},
                )
            )
        return documents

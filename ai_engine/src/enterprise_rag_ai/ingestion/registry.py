"""Processor registry."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlparse

from .models import Document
from .processors import (
    AudioProcessor,
    CsvProcessor,
    DocxProcessor,
    HtmlProcessor,
    ImageProcessor,
    JsonProcessor,
    MarkdownProcessor,
    PdfProcessor,
    PptxProcessor,
    Processor,
    TextProcessor,
    VideoProcessor,
    WebUrlProcessor,
    XlsProcessor,
    XlsxProcessor,
    XmlProcessor,
)


class ProcessorRegistry:
    def __init__(self) -> None:
        self._processors: list[Processor] = []
        self._by_extension: dict[str, Processor] = {}

    def register(
        self, processor: Processor, *, extensions: Iterable[str] | None = None
    ) -> Processor:
        if isinstance(processor, str) and isinstance(extensions, Processor):
            extension = processor
            processor = extensions
            extensions = (extension,)
        self._processors.append(processor)
        for extension in extensions or getattr(processor, "extensions", ()):
            key = extension.lower()
            if not key.startswith("."):
                key = f".{key}"
            self._by_extension[key] = processor
        return processor

    def unregister(self, processor: Processor) -> None:
        if processor in self._processors:
            self._processors.remove(processor)
        for key, value in list(self._by_extension.items()):
            if value is processor:
                del self._by_extension[key]

    def get_processor(self, source: str | Path) -> Processor | None:
        text = str(source)
        parsed = urlparse(text)
        if parsed.scheme in {"http", "https"}:
            return WebUrlProcessor()
        path = Path(text)
        suffix = path.suffix.lower()
        if path.is_file():
            try:
                with path.open("rb") as stream:
                    signature = stream.read(16)
            except OSError:
                signature = b""
            if signature.startswith(b"%PDF") and suffix != ".pdf":
                return None
            if signature.startswith(b"\x89PNG") and suffix not in {".png", ".apng"}:
                return None
            if signature.startswith(b"\xff\xd8\xff") and suffix not in {".jpg", ".jpeg"}:
                return None
        return self._by_extension.get(suffix)

    def get(self, source: str | Path) -> Processor | None:
        return self.get_processor(source)

    def process(self, source: str | Path, **kwargs: object) -> Document:
        processor = self.get_processor(source)
        if processor is None:
            raise ValueError(f"No processor registered for source: {source}")
        return processor.process(source, **kwargs)

    def ingest(self, source: str | Path, **kwargs: object) -> Document:
        return self.process(source, **kwargs)


def create_default_registry() -> ProcessorRegistry:
    registry = ProcessorRegistry()
    for processor in (
        TextProcessor(),
        MarkdownProcessor(),
        HtmlProcessor(),
        DocxProcessor(),
        PptxProcessor(),
        PdfProcessor(),
        CsvProcessor(),
        XlsxProcessor(),
        XlsProcessor(),
        AudioProcessor(),
        VideoProcessor(),
        JsonProcessor(),
        XmlProcessor(),
        ImageProcessor(),
    ):
        registry.register(processor)
    return registry


default_registry = create_default_registry()
get_processor_registry = lambda: default_registry

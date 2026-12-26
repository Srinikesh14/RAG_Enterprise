"""Document parsing routing and OCR orchestration."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .models import Document, DocumentMetadata
from .registry import ProcessorRegistry
from .validation import detect_mime_type, validate_file


class OcrEngine(Protocol):
    def extract(self, path: str | Path, *, languages: str = "eng") -> tuple[str, float | None]:
        """Return extracted text and an optional average confidence."""


class TesseractOcrEngine:
    """Optional Tesseract adapter; no OCR dependency is required at import time."""

    def extract(self, path: str | Path, *, languages: str = "eng") -> tuple[str, float | None]:
        try:
            import pytesseract
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("OCR requires the optional 'Pillow' and 'pytesseract' dependencies") from exc

        executable = Path(os.getenv("RAG_TESSERACT_PATH", r"C:\Program Files\Tesseract-OCR\tesseract.exe"))
        if executable.is_file():
            pytesseract.pytesseract.tesseract_cmd = str(executable)

        with Image.open(path) as image:
            text = pytesseract.image_to_string(image, lang=languages).strip()
            try:
                data = pytesseract.image_to_data(
                    image, lang=languages, output_type=pytesseract.Output.DICT
                )
                confidences = [
                    float(value)
                    for value in data.get("conf", [])
                    if str(value).strip() not in {"", "-1"}
                ]
                confidence = sum(confidences) / len(confidences) if confidences else None
            except (pytesseract.TesseractError, RuntimeError, OSError):
                confidence = None
        return text, confidence


@dataclass(frozen=True)
class ParsingConfig:
    max_file_size_bytes: int = 100 * 1024 * 1024
    ocr_languages: str = "eng"
    low_ocr_confidence_threshold: float = 60.0
    timeout_seconds: float = 120.0

    @classmethod
    def from_environment(cls) -> ParsingConfig:
        return cls(
            max_file_size_bytes=int(
                os.getenv("RAG_DOCUMENT_MAX_BYTES", str(100 * 1024 * 1024))
            ),
            ocr_languages=os.getenv("RAG_OCR_LANGUAGES", "eng"),
            low_ocr_confidence_threshold=float(
                os.getenv("RAG_OCR_MIN_CONFIDENCE", "60")
            ),
            timeout_seconds=float(os.getenv("RAG_DOCUMENT_TIMEOUT_SECONDS", "120")),
        )


class FormatDetector:
    """Detect formats from signatures and MIME data, with the suffix as a final hint."""

    signature_types = (
        (b"%PDF-", "application/pdf", ".pdf"),
        (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
        (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
        (b"GIF87a", "image/gif", ".gif"),
        (b"GIF89a", "image/gif", ".gif"),
        (b"II*\x00", "image/tiff", ".tiff"),
        (b"MM\x00*", "image/tiff", ".tiff"),
        (b"PK\x03\x04", "application/zip", ".zip"),
    )

    def detect(self, path: str | Path) -> tuple[str, str | None]:
        file_path = Path(path)
        with file_path.open("rb") as stream:
            signature = stream.read(16)
        for prefix, mime_type, _ in self.signature_types:
            if signature.startswith(prefix):
                if mime_type == "application/zip":
                    suffix = file_path.suffix.lower()
                    oooxml = {
                        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    }
                    return (suffix.lstrip(".") or "zip", oooxml.get(suffix, "application/zip"))
                return (file_path.suffix.lower().lstrip(".") or prefix.hex(), mime_type)
        mime_type = detect_mime_type(file_path)
        return (file_path.suffix.lower().lstrip(".") or "unknown", mime_type)


class DocumentParsingEngine:
    """Routes a validated local file through the existing canonical ingestion registry."""

    def __init__(
        self,
        registry: ProcessorRegistry | None = None,
        *,
        config: ParsingConfig | None = None,
        ocr_engine: OcrEngine | None = None,
    ) -> None:
        self.registry = registry or ProcessorRegistry()
        if registry is None:
            from .registry import default_registry

            self.registry = default_registry
        self.config = config or ParsingConfig.from_environment()
        self.ocr_engine = ocr_engine or TesseractOcrEngine()
        self.detector = FormatDetector()

    def parse(self, source: str | Path) -> Document:
        path = Path(source)
        started = time.monotonic()
        validation = validate_file(
            path,
            max_size_bytes=self.config.max_file_size_bytes,
        )
        if not validation.valid:
            document = Document(metadata=DocumentMetadata(source=str(path), filename=path.name))
            document.metadata.extra.update(
                {
                    "extraction_status": "failed",
                    "extraction_error": "; ".join(validation.errors),
                    "processing_time_seconds": round(time.monotonic() - started, 6),
                }
            )
            return document

        try:
            detected_type, detected_mime = self.detector.detect(path)
            processor = self.registry.get_processor(path)
            if processor is None:
                document = Document(metadata=DocumentMetadata(
                    source=str(path),
                    filename=path.name,
                    mime_type=detected_mime,
                    size_bytes=validation.size_bytes,
                    sha256=validation.sha256,
                ))
                document.metadata.extra.update(
                    {
                        "extraction_status": "failed",
                        "extraction_error": f"Unsupported document format: {detected_type}",
                        "processing_time_seconds": round(time.monotonic() - started, 6),
                    }
                )
                return document

            document = processor.process(
                path,
                ocr_engine=self.ocr_engine,
                ocr_languages=self.config.ocr_languages,
            )
            extraction_error = document.metadata.extra.get("extraction_error")
            has_extracted_content = bool(document.tables or document.images or document.structured)
            has_extracted_content = has_extracted_content or any(
                bool(getattr(item, "text", "").strip()) for item in document.content
            )
            if extraction_error and not has_extracted_content:
                extraction_status = "failed"
            elif document.text or has_extracted_content:
                extraction_status = "success"
            else:
                extraction_status = "empty"
            document.metadata.extra.update(
                {
                    "extraction_status": extraction_status,
                    "detected_type": detected_type,
                    "detected_mime": detected_mime,
                    "processing_time_seconds": round(time.monotonic() - started, 6),
                    "ocr_used": bool(document.metadata.extra.get("ocr_used")),
                    "parser_used": processor.__class__.__name__,
                    "warnings": list(document.metadata.extra.get("warnings", [])),
                }
            )
            return document
        except Exception as exc:  # noqa: BLE001
            document = Document(metadata=DocumentMetadata(
                source=str(path),
                filename=path.name,
                mime_type=validation.mime_type,
                size_bytes=validation.size_bytes,
                sha256=validation.sha256,
            ))
            document.metadata.extra.update(
                {
                    "extraction_status": "failed",
                    "extraction_error": f"{exc.__class__.__name__}: {exc}",
                    "processing_time_seconds": round(time.monotonic() - started, 6),
                }
            )
            return document

    def parse_and_structure(
        self,
        source: str | Path,
        *,
        intelligence_config: Any | None = None,
    ) -> tuple[Document, Any]:
        """Parse Module 4 output and transform it with Module 5."""
        from .intelligence import DocumentIntelligenceEngine, IntelligenceConfig

        document = self.parse(source)
        config = intelligence_config or IntelligenceConfig.from_environment()
        structured = DocumentIntelligenceEngine(config).process(document)
        return document, structured

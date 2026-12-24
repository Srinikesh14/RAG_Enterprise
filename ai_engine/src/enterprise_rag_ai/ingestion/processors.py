"""Document processors and the processor registry."""

from __future__ import annotations

import csv
import json
import os
import re
import urllib.parse
import urllib.request
import zipfile
from abc import ABC, abstractmethod
from html import unescape
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from .models import (
    Document,
    DocumentMetadata,
    ImageContent,
    StructuredContent,
    TableContent,
    TextContent,
)
from .validation import compute_sha256, detect_mime_type


class Processor(ABC):
    extensions: tuple[str, ...] = ()
    mime_types: tuple[str, ...] = ()

    @abstractmethod
    def process(self, source: str | Path, **kwargs: Any) -> Document:
        """Process a source into a canonical Document."""

    def ingest(self, source: str | Path, **kwargs: Any) -> Document:
        return self.process(source, **kwargs)

    def extract(self, source: str | Path, **kwargs: Any) -> Document:
        return self.process(source, **kwargs)


class BaseProcessor(Processor):
    """Useful base name retained for callers implementing custom processors."""

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        raise NotImplementedError


def _metadata(source: str | Path, mime_type: str | None = None) -> DocumentMetadata:
    text_source = str(source)
    parsed = urllib.parse.urlparse(text_source)
    if parsed.scheme in {"http", "https"}:
        name = Path(parsed.path).name or None
        return DocumentMetadata(source=text_source, filename=name, mime_type=mime_type)

    path = Path(source)
    size = path.stat().st_size if path.is_file() else None
    sha = compute_sha256(path) if path.is_file() else None
    return DocumentMetadata(
        source=str(path),
        filename=path.name,
        mime_type=mime_type or detect_mime_type(path),
        size_bytes=size,
        sha256=sha,
    )


def _read_text(path: Path, encoding: str = "utf-8") -> str:
    try:
        return path.read_text(encoding=encoding)
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def _safe_link_target(target: str, source: str | Path) -> str | None:
    target = target.strip()
    if not target:
        return None

    source_url = urllib.parse.urlparse(str(source))
    if source_url.scheme in {"http", "https"}:
        target = urllib.parse.urljoin(str(source), target)
    parsed = urllib.parse.urlparse(target)
    if parsed.scheme in {"http", "https"}:
        if not parsed.hostname or parsed.username or parsed.password:
            return None
        return target
    if parsed.scheme in {"mailto", "tel"}:
        return target
    if not parsed.scheme and not target.startswith("//"):
        return target
    return None


class TextProcessor(BaseProcessor):
    extensions = (".txt",)
    mime_types = ("text/plain",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        encoding = kwargs.get("encoding", "utf-8")
        try:
            text = path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8", errors="replace")
        document = Document(metadata=_metadata(path))
        document.add_text(text)
        return document


class MarkdownProcessor(BaseProcessor):
    extensions = (".md", ".markdown")
    mime_types = ("text/markdown",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        text = _read_text(path, kwargs.get("encoding", "utf-8"))
        document = Document(metadata=_metadata(path, "text/markdown"))
        document.add_text(text)
        document.metadata.extra["format"] = "markdown"
        document.metadata.extra["heading_count"] = len(re.findall(r"(?m)^#{1,6}\s+", text))
        for label, target in re.findall(r"(?<!!)\[([^\]]+)\]\(([^)]+)\)", text):
            safe_target = _safe_link_target(target, path)
            if safe_target:
                document.add_link(label, safe_target, extraction_method="markdown")
        document.metadata.extra["link_count"] = len(document.links)
        return document


class HtmlProcessor(BaseProcessor):
    extensions = (".html", ".htm")
    mime_types = ("text/html",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        html = _read_text(path, kwargs.get("encoding", "utf-8"))
        document = Document(metadata=_metadata(path, "text/html"))

        title = ""
        text = ""
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "html.parser")
            title = soup.title.get_text(" ", strip=True) if soup.title else ""
            for element in soup(["script", "style", "noscript", "nav", "footer"]):
                element.decompose()
            text = soup.get_text("\n", strip=True)
            for index, heading in enumerate(soup.select("h1, h2, h3, h4, h5, h6"), start=1):
                value = heading.get_text(" ", strip=True)
                if value:
                    item = TextContent(
                        text=value,
                        section=heading.name,
                        extraction_method="beautifulsoup",
                        provenance={"document": str(path), "html_tag": heading.name},
                    )
                    document.content.append(item)
            for index, anchor in enumerate(soup.find_all("a", href=True), start=1):
                safe_target = _safe_link_target(anchor["href"], path)
                if safe_target:
                    document.add_link(
                        anchor.get_text(" ", strip=True) or safe_target,
                        safe_target,
                        extraction_method="beautifulsoup",
                        provenance={"html_anchor_index": index},
                    )
            for index, table_tag in enumerate(soup.find_all("table"), start=1):
                rows = [
                    [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])]
                    for row in table_tag.find_all("tr")
                ]
                rows = [row for row in rows if row]
                table = TableContent(
                    name=f"Table {index}",
                    headers=rows[0] if rows else [],
                    rows=rows[1:] if rows else [],
                    extraction_method="beautifulsoup",
                    provenance={"document": str(path), "table_index": index},
                )
                document.tables.append(table)
                document.content.append(table)
        except ImportError:
            title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
            title = (
                unescape(re.sub(r"<[^>]+>", " ", title_match.group(1))).strip()
                if title_match
                else ""
            )
            text = unescape(re.sub(r"<[^>]+>", " ", html))
            text = re.sub(r"\s+", " ", text).strip()

        document.metadata.title = title or document.metadata.title
        document.metadata.extra["format"] = "html"
        document.metadata.extra["link_count"] = len(document.links)
        document.add_text(text)
        return document


class DocxProcessor(BaseProcessor):
    extensions = (".docx",)
    mime_types = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        paragraphs: list[str] = []
        paragraph_items: list[TextContent] = []
        tables: list[TableContent] = []
        links: list[dict[str, Any]] = []
        title = ""
        try:
            from docx import Document as DocxDocument

            package = DocxDocument(str(path))
            for index, paragraph in enumerate(package.paragraphs, start=1):
                value = paragraph.text.strip()
                if not value:
                    continue
                paragraphs.append(value)
                item = TextContent(
                    text=value,
                    section=paragraph.style.name if paragraph.style else None,
                    extraction_method="python-docx",
                    provenance={"document": str(path), "paragraph_index": index},
                )
                item.metadata["heading"] = bool(
                    paragraph.style and paragraph.style.name.lower().startswith("heading")
                )
                item.metadata["style"] = paragraph.style.name if paragraph.style else None
                paragraph_items.append(item)
                for hyperlink in paragraph._p.iter():
                    if not hyperlink.tag.endswith("}hyperlink"):
                        continue
                    relationship_id = hyperlink.get(
                        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                    )
                    relationship = package.part.rels.get(relationship_id)
                    if relationship is None:
                        continue
                    target = _safe_link_target(relationship.target_ref, path)
                    label = "".join(
                        node.text or ""
                        for node in hyperlink.iter()
                        if node.tag.endswith("}t")
                    ).strip()
                    if target:
                        links.append(
                            {
                                "text": label or target,
                                "url": target,
                                "paragraph_index": index,
                            }
                        )
            title = paragraphs[0] if paragraphs else ""
            for index, table in enumerate(package.tables, start=1):
                rows = [[cell.text for cell in row.cells] for row in table.rows]
                headers = rows[0] if rows else []
                data_rows = rows[1:] if rows else []
                tables.append(
                    TableContent(
                        name=f"Table {index}",
                        headers=headers,
                        rows=data_rows,
                        extraction_method="python-docx",
                        provenance={"document": str(path), "table_index": index},
                    )
                )
        except Exception:  # noqa: BLE001
            # A zip/XML fallback keeps DOCX text extraction available without python-docx.
            try:
                namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                with zipfile.ZipFile(path) as archive:
                    root = ElementTree.fromstring(archive.read("word/document.xml"))
                    for paragraph in root.iter(namespace + "p"):
                        text = "".join(
                            node.text or "" for node in paragraph.iter(namespace + "t")
                        ).strip()
                        if text:
                            paragraphs.append(text)
                title = paragraphs[0] if paragraphs else ""
            except (KeyError, zipfile.BadZipFile, ElementTree.ParseError):
                pass

        document = Document(metadata=_metadata(path))
        document.metadata.title = title or None
        document.add_text("\n".join(paragraphs))
        document.tables.extend(tables)
        document.content.extend(tables)
        document.content.extend(paragraph_items)
        for link in links:
            document.add_link(
                link["text"],
                link["url"],
                extraction_method="python-docx",
                provenance={
                    "document": str(path),
                    "paragraph_index": link["paragraph_index"],
                },
            )
        document.metadata.extra["paragraph_count"] = len(paragraphs)
        document.metadata.extra["table_count"] = len(tables)
        document.metadata.extra["link_count"] = len(document.links)
        return document


class PptxProcessor(BaseProcessor):
    extensions = (".pptx",)
    mime_types = ("application/vnd.openxmlformats-officedocument.presentationml.presentation",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        slides: list[str] = []
        content: list[TextContent | TableContent] = []
        tables: list[TableContent] = []
        slide_links: list[dict[str, Any]] = []
        image_count = 0
        try:
            from pptx import Presentation
            from pptx.enum.shapes import MSO_SHAPE_TYPE

            presentation = Presentation(str(path))
            for index, slide in enumerate(presentation.slides, start=1):
                texts = [
                    shape.text.strip()
                    for shape in slide.shapes
                    if hasattr(shape, "text") and shape.text.strip()
                ]
                if texts:
                    value = "\n".join(texts)
                    slides.append(f"Slide {index}\n" + value)
                    content.append(
                        TextContent(
                            text=value,
                            page_number=index,
                            section=f"Slide {index}",
                            extraction_method="python-pptx",
                            provenance={"document": str(path), "slide_number": index},
                        )
                    )
                for shape in slide.shapes:
                    if getattr(shape, "shape_type", None) == MSO_SHAPE_TYPE.PICTURE:
                        image_count += 1
                    if getattr(shape, "has_table", False):
                        table_rows = [
                            [cell.text.strip() for cell in row.cells]
                            for row in shape.table.rows
                        ]
                        table = TableContent(
                            name=f"Slide {index} Table {len(tables) + 1}",
                            headers=table_rows[0] if table_rows else [],
                            rows=table_rows[1:] if table_rows else [],
                            page_number=index,
                            extraction_method="python-pptx",
                            provenance={"document": str(path), "slide_number": index},
                        )
                        tables.append(table)
                        content.append(table)
                    if hasattr(shape, "click_action"):
                        target = _safe_link_target(shape.click_action.hyperlink.address, path)
                        if target:
                            slide_links.append(
                                {
                                    "text": getattr(shape, "text", "").strip() or target,
                                    "url": target,
                                    "slide_number": index,
                                }
                            )
        except ImportError:
            with zipfile.ZipFile(path) as archive:
                slide_names = sorted(
                    name
                    for name in archive.namelist()
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                )
                for index, slide_name in enumerate(slide_names, start=1):
                    root = ElementTree.fromstring(archive.read(slide_name))
                    texts = [
                        node.text.strip()
                        for node in root.iter(
                            "{http://schemas.openxmlformats.org/drawingml/2006/main}t"
                        )
                        if node.text and node.text.strip()
                    ]
                    if texts:
                        slides.append(f"Slide {index}\n" + "\n".join(texts))

        document = Document(metadata=_metadata(path))
        document.metadata.extra["slide_count"] = len(slides)
        document.metadata.extra["table_count"] = len(tables)
        document.metadata.extra["image_count"] = image_count
        document.add_text("\n\n".join(slides))
        document.tables.extend(tables)
        document.content.extend(content)
        for link in slide_links:
            document.add_link(
                link["text"],
                link["url"],
                extraction_method="python-pptx",
                provenance={"document": str(path), "slide_number": link["slide_number"]},
            )
        document.metadata.extra["link_count"] = len(document.links)
        return document


class PdfProcessor(BaseProcessor):
    extensions = (".pdf",)
    mime_types = ("application/pdf",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        pages: list[str] = []
        content: list[TextContent] = []
        title = None
        ocr_pages: list[int] = []
        warnings: list[str] = []
        links: list[dict[str, Any]] = []
        tables: list[TableContent] = []
        page_count = 0
        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz

            pdf = fitz.open(str(path))
            page_count = pdf.page_count
            title = pdf.metadata.get("title") or None
            for index, page in enumerate(pdf, start=1):
                for link in page.get_links():
                    raw_target = link.get("uri", "")
                    if not raw_target and link.get("page", -1) >= 0:
                        raw_target = f"#page={link['page'] + 1}"
                    target = _safe_link_target(raw_target, path)
                    if target:
                        links.append(
                            {
                                "url": target,
                                "text": (
                                    f"Go to page {link['page'] + 1}"
                                    if link.get("page", -1) >= 0
                                    else target
                                ),
                                "page_number": index,
                                "rect": list(link["from"]) if link.get("from") else None,
                            }
                        )
                try:
                    found_tables = page.find_tables()
                    for table_index, extracted_table in enumerate(found_tables.tables, start=1):
                        extracted_rows = extracted_table.extract()
                        if not extracted_rows:
                            continue
                        normalized_rows = [
                            [str(cell).strip() if cell is not None else "" for cell in row]
                            for row in extracted_rows
                        ]
                        tables.append(
                            TableContent(
                                name=f"Page {index} Table {table_index}",
                                headers=normalized_rows[0],
                                rows=normalized_rows[1:],
                                page_number=index,
                                extraction_method="pymupdf.find_tables",
                                provenance={
                                    "document": str(path),
                                    "page_number": index,
                                    "bbox": list(extracted_table.bbox),
                                },
                            )
                        )
                except (AttributeError, RuntimeError, ValueError) as exc:
                    warnings.append(f"Table detection failed on page {index}: {exc}")

                text = page.get_text("text").strip()
                if len(text) >= 40:
                    pages.append(f"Page {index}\n{text}")
                    content.append(
                        TextContent(
                            text=text,
                            page_number=index,
                            extraction_method="pymupdf",
                            provenance={"document": str(path), "page_number": index},
                        )
                    )
                else:
                    ocr_pages.append(index)
                    ocr_engine = kwargs.get("ocr_engine")
                    if ocr_engine is not None:
                        try:
                            pixmap = page.get_pixmap(dpi=200)
                            import tempfile

                            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image:
                                image_path = image.name
                            pixmap.save(image_path)
                            try:
                                ocr_text, confidence = ocr_engine.extract(
                                    image_path,
                                    languages=kwargs.get("ocr_languages", "eng"),
                                )
                            finally:
                                Path(image_path).unlink(missing_ok=True)
                            if ocr_text:
                                pages.append(f"Page {index}\n{ocr_text}")
                                content.append(
                                    TextContent(
                                        text=ocr_text,
                                        page_number=index,
                                        extraction_method="pymupdf+tesseract",
                                        extraction_confidence=confidence,
                                        provenance={"document": str(path), "page_number": index},
                                    )
                                )
                        except Exception as exc:  # noqa: BLE001
                            ocr_pages.append(index)
                            warnings.append(f"OCR page {index} failed: {exc}")
                            continue
            pdf.close()
            document_error = ""
        except ImportError:
            try:
                from PyPDF2 import PdfReader

                reader = PdfReader(str(path))
                page_count = len(reader.pages)
                for index, page in enumerate(reader.pages, start=1):
                    text = page.extract_text() or ""
                    if text.strip():
                        pages.append(f"Page {index}\n{text.strip()}")
                        content.append(
                            TextContent(
                                text=text.strip(),
                                page_number=index,
                                extraction_method="pypdf2",
                                provenance={"document": str(path), "page_number": index},
                            )
                        )
                metadata = reader.metadata
                title = getattr(metadata, "title", None) if metadata else None
                document_error = ""
            except Exception as exc:  # noqa: BLE001
                document_error = str(exc)
        except Exception as exc:  # noqa: BLE001
            document_error = str(exc)
        else:
            pass

        document = Document(metadata=_metadata(path, "application/pdf"))
        document.metadata.title = title or None
        document.metadata.extra["page_count"] = page_count or len(pages)
        document.metadata.extra["text_extracted"] = bool(pages)
        document.metadata.extra["extraction_error"] = document_error or None
        document.metadata.extra["ocr_pages"] = ocr_pages
        document.metadata.extra["ocr_used"] = bool(ocr_pages and kwargs.get("ocr_engine"))
        document.metadata.extra["warnings"] = warnings
        document.metadata.extra["table_count"] = len(tables)
        document.metadata.extra["link_count"] = len(links)
        document.add_text("\n\n".join(pages))
        document.content.extend(content)
        document.tables.extend(tables)
        document.content.extend(tables)
        for link in links:
            document.add_link(
                link["text"] if link.get("text") else link["url"],
                link["url"],
                extraction_method="pymupdf",
                provenance={
                    "document": str(path),
                    "page_number": link["page_number"],
                    "rect": link["rect"],
                },
            )
        return document


class CsvProcessor(BaseProcessor):
    extensions = (".csv",)
    mime_types = ("text/csv",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        encoding = kwargs.get("encoding", "utf-8-sig")
        dialect = kwargs.get("dialect", "excel")
        with path.open("r", encoding=encoding, newline="") as stream:
            reader = csv.reader(stream, dialect=dialect)
            rows = [row for row in reader]
        headers = rows[0] if rows else []
        data = rows[1:] if rows else []
        table = TableContent(name=path.stem, headers=headers, rows=data)
        document = Document(metadata=_metadata(path, "text/csv"))
        document.tables.append(table)
        document.text = "\n".join(",".join(row) for row in rows)
        document.content.append(table)
        return document


class XlsxProcessor(BaseProcessor):
    extensions = (".xlsx",)
    mime_types = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        tables: list[TableContent] = []
        text_parts: list[str] = []
        try:
            from openpyxl import load_workbook

            workbook = load_workbook(str(path), read_only=True, data_only=True)
            formula_workbook = load_workbook(str(path), read_only=False, data_only=False)
            for worksheet in workbook.worksheets:
                rows = [[value for value in row] for row in worksheet.iter_rows(values_only=True)]
                rows = [row for row in rows if any(value is not None for value in row)]
                formula_sheet = formula_workbook[worksheet.title]
                formulas = {
                    cell.coordinate: cell.value
                    for row in formula_sheet.iter_rows()
                    for cell in row
                    if isinstance(cell.value, str) and cell.value.startswith("=")
                }
                table = TableContent(
                    name=worksheet.title,
                    headers=[
                        str(value) if value is not None else ""
                        for value in (rows[0] if rows else [])
                    ],
                    rows=[
                        [str(value) if value is not None else "" for value in row]
                        for row in (rows[1:] if rows else [])
                    ],
                    extraction_method="openpyxl",
                    provenance={
                        "document": str(path),
                        "worksheet": worksheet.title,
                        "merged_cells": [
                            str(cell_range)
                            for cell_range in (
                                formula_workbook[worksheet.title].merged_cells.ranges
                            )
                        ],
                    },
                    metadata={"formulas": formulas},
                )
                tables.append(table)
                text_parts.append(
                    f"{worksheet.title}\n" + "\n".join("\t".join(map(str, row)) for row in rows)
                )
        except ImportError:
            # XLSX is an OOXML ZIP: extract shared strings and sheet XML as a dependency-free fallback.
            with zipfile.ZipFile(path) as archive:
                shared: list[str] = []
                if "xl/sharedStrings.xml" in archive.namelist():
                    root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
                    for si in root:
                        shared.append(
                            "".join(
                                node.text or "" for node in si.iter() if node.tag.endswith("}t")
                            )
                        )
                for sheet_name in sorted(
                    name
                    for name in archive.namelist()
                    if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name)
                ):
                    root = ElementTree.fromstring(archive.read(sheet_name))
                    texts: list[str] = []
                    for cell in root.iter():
                        if cell.tag.endswith("}c"):
                            value_node = next((n for n in cell if n.tag.endswith("}v")), None)
                            if value_node is not None and value_node.text:
                                if cell.attrib.get("t") == "s":
                                    index = int(value_node.text)
                                    texts.append(shared[index] if index < len(shared) else "")
                                else:
                                    texts.append(value_node.text)
                    if texts:
                        tables.append(
                            TableContent(
                                name=sheet_name,
                                headers=[texts[0]],
                                rows=[[text] for text in texts[1:]],
                            )
                        )
                        text_parts.append("\n".join(texts))

        document = Document(metadata=_metadata(path))
        document.tables.extend(tables)
        document.content.extend(tables)
        document.text = "\n\n".join(text_parts)
        document.metadata.extra["worksheet_count"] = len(tables)
        return document


class XlsProcessor(BaseProcessor):
    """Legacy XLS support through xlrd when available."""

    extensions = (".xls",)
    mime_types = ("application/vnd.ms-excel",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        tables: list[TableContent] = []
        text_parts: list[str] = []
        try:
            import xlrd

            workbook = xlrd.open_workbook(str(path), on_demand=True)
            for sheet_name in workbook.sheet_names():
                sheet = workbook.sheet_by_name(sheet_name)
                rows = [
                    [sheet.cell_value(row, column) for column in range(sheet.ncols)]
                    for row in range(sheet.nrows)
                ]
                rows = [row for row in rows if any(value not in (None, "") for value in row)]
                table = TableContent(
                    name=sheet_name,
                    headers=[str(value) for value in (rows[0] if rows else [])],
                    rows=[[str(value) for value in row] for row in (rows[1:] if rows else [])],
                )
                tables.append(table)
                text_parts.append(
                    sheet_name + "\n" + "\n".join("\t".join(map(str, row)) for row in rows)
                )
        except ImportError as exc:
            raise RuntimeError("XLS ingestion requires the optional 'xlrd' dependency") from exc

        document = Document(metadata=_metadata(path, "application/vnd.ms-excel"))
        document.tables.extend(tables)
        document.content.extend(tables)
        document.text = "\n\n".join(text_parts)
        document.metadata.extra["worksheet_count"] = len(tables)
        return document


class JsonProcessor(BaseProcessor):
    extensions = (".json", ".jsonl")
    mime_types = ("application/json", "application/jsonl", "application/x-ndjson")

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        raw = _read_text(path, kwargs.get("encoding", "utf-8"))
        if path.suffix.lower() == ".jsonl":
            data: Any = [json.loads(line) for line in raw.splitlines() if line.strip()]
        else:
            data = json.loads(raw)
        document = Document(metadata=_metadata(path, "application/json"))
        document.structured.append(StructuredContent(data=data))
        document.content.append(document.structured[-1])
        document.text = json.dumps(data, ensure_ascii=False, indent=2)
        return document


class XmlProcessor(BaseProcessor):
    extensions = (".xml",)
    mime_types = ("application/xml", "text/xml")

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        root = ElementTree.parse(path).getroot()

        def to_dict(element: ElementTree.Element) -> dict[str, Any]:
            result: dict[str, Any] = {}
            if element.attrib:
                result["@attributes"] = dict(element.attrib)
            children = list(element)
            if children:
                for child in children:
                    key = child.tag.rsplit("}", 1)[-1]
                    value = to_dict(child)
                    if key in result:
                        old = result[key]
                        result[key] = old if isinstance(old, list) else [old]
                        result[key].append(value)
                    else:
                        result[key] = value
            text = (element.text or "").strip()
            if text:
                result["#text"] = text
            return result

        data = {root.tag.rsplit("}", 1)[-1]: to_dict(root)}
        text_parts = [
            (node.text or "").strip() for node in root.iter() if (node.text or "").strip()
        ]
        document = Document(metadata=_metadata(path, "application/xml"))
        document.structured.append(StructuredContent(data=data))
        document.content.append(document.structured[-1])
        document.text = "\n".join(text_parts)
        return document


class ImageProcessor(BaseProcessor):
    extensions = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp")
    mime_types = ("image/png", "image/jpeg", "image/gif", "image/bmp", "image/tiff", "image/webp")

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        width = height = None
        image_format = None
        alt_text = ""
        confidence = None
        try:
            from PIL import Image

            with Image.open(path) as image:
                width, height = image.size
                image_format = image.format
        except ImportError:
            pass

        try:
            import pytesseract
            from PIL import Image
            executable = Path(
                os.getenv("RAG_TESSERACT_PATH", r"C:\Program Files\Tesseract-OCR\tesseract.exe")
            )
            if executable.is_file():
                pytesseract.pytesseract.tesseract_cmd = str(executable)

            languages = kwargs.get("ocr_languages", "eng")
            alt_text = pytesseract.image_to_string(str(path), lang=languages).strip()
            data = pytesseract.image_to_data(
                str(path),
                lang=languages,
                output_type=pytesseract.Output.DICT,
            )
            scores = [
                float(value)
                for value in data.get("conf", [])
                if str(value).strip() not in {"", "-1"}
            ]
            confidence = sum(scores) / len(scores) if scores else None
        except (ImportError, RuntimeError, OSError):
            alt_text = ""

        item = ImageContent(
            path=str(path),
            width=width,
            height=height,
            format=image_format,
            alt_text=alt_text,
            extraction_method="tesseract" if alt_text else None,
            extraction_confidence=confidence,
            provenance={"document": str(path), "image_format": image_format},
        )
        document = Document(metadata=_metadata(path))
        document.images.append(item)
        document.content.append(item)
        return document


class WebUrlProcessor(BaseProcessor):
    mime_types = ("text/html",)

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        url = str(source)
        from .validation import validate_public_http_url

        url = validate_public_http_url(url)
        timeout = kwargs.get("timeout", 20.0)
        request = urllib.request.Request(url, headers={"User-Agent": "Enterprise-RAG/1.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            html = response.read().decode(
                response.headers.get_content_charset() or "utf-8", "replace"
            )
            final_url = response.geturl()

        return (
            HtmlProcessor().process(final_url, _html=html)
            if False
            else self._process_html(final_url, html)
        )

    def _process_html(self, url: str, html: str) -> Document:
        title = ""
        text = ""
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "html.parser")
            title = soup.title.get_text(" ", strip=True) if soup.title else ""
            for element in soup(["script", "style", "noscript"]):
                element.decompose()
            text = soup.get_text("\n", strip=True)
        except ImportError:
            match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
            title = unescape(re.sub(r"<[^>]+>", " ", match.group(1))).strip() if match else ""
            text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()
        document = Document(metadata=_metadata(url, "text/html"))
        document.metadata.title = title or None
        document.add_text(text)
        document.metadata.extra["format"] = "html"
        return document


class AudioProcessor(BaseProcessor):
    """Optional Faster-Whisper transcription with segment timestamps."""

    extensions = (".mp3", ".wav", ".m4a", ".ogg", ".flac")
    mime_types = ("audio/mpeg", "audio/wav", "audio/x-wav", "audio/ogg", "audio/flac")

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        document = Document(metadata=_metadata(path))
        try:
            from faster_whisper import WhisperModel

            model_size = kwargs.get("model_size", "base")
            model = WhisperModel(model_size, device=kwargs.get("device", "cpu"))
            segments, info = model.transcribe(str(path), language=kwargs.get("language"))
            text_parts: list[str] = []
            for segment in segments:
                text_parts.append(f"[{segment.start:.2f}-{segment.end:.2f}] {segment.text.strip()}")
            document.text = "\n".join(text_parts)
            document.metadata.language = getattr(info, "language", None)
            document.metadata.extra["duration_seconds"] = getattr(info, "duration", None)
            document.metadata.extra["transcription_status"] = "completed"
        except ImportError:
            document.metadata.extra["transcription_status"] = (
                "dependency_unavailable:faster-whisper"
            )
        return document


class VideoProcessor(BaseProcessor):
    """Optional FFmpeg/OpenCV metadata and sampled-frame scaffold."""

    extensions = (".mp4", ".mov", ".mkv", ".avi", ".webm")
    mime_types = ("video/mp4", "video/quicktime", "video/x-matroska", "video/webm")

    def process(self, source: str | Path, **kwargs: Any) -> Document:
        path = Path(source)
        document = Document(metadata=_metadata(path))
        try:
            import cv2

            capture = cv2.VideoCapture(str(path))
            fps = capture.get(cv2.CAP_PROP_FPS)
            frame_count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            capture.release()
            document.metadata.extra.update(
                {
                    "fps": fps or None,
                    "frame_count": int(frame_count) if frame_count else None,
                    "width": width or None,
                    "height": height or None,
                    "processing_status": "metadata_extracted",
                }
            )
        except ImportError:
            document.metadata.extra["processing_status"] = "dependency_unavailable:opencv"
        return document


# Conventional aliases for format names and structural processing.
TxtProcessor = TextProcessor
TXTProcessor = TextProcessor
HTMLProcessor = HtmlProcessor
MarkdownDocumentProcessor = MarkdownProcessor
DOCXProcessor = DocxProcessor
PPTXProcessor = PptxProcessor
PDFProcessor = PdfProcessor
CSVProcessor = CsvProcessor
XLSXProcessor = XlsxProcessor
XLSProcessor = XlsProcessor
JSONProcessor = JsonProcessor
XMLProcessor = XmlProcessor
URLProcessor = WebUrlProcessor
AudioDocumentProcessor = AudioProcessor
VideoDocumentProcessor = VideoProcessor

from pathlib import Path

import pytest
from PIL import Image

from enterprise_rag_ai.ingestion import (
    CsvProcessor,
    DocumentParsingEngine,
    DocxProcessor,
    FormatDetector,
    HtmlProcessor,
    ImageProcessor,
    JsonProcessor,
    LocalFileConnector,
    MarkdownProcessor,
    PdfProcessor,
    ProcessorRegistry,
    TextProcessor,
    XmlProcessor,
    analyze_document,
    analyze_structure,
    compute_sha256,
    validate_file,
    validate_public_http_url,
)


def test_validation_and_hash(tmp_path: Path) -> None:
    source = tmp_path / "notes.txt"
    source.write_text("hello", encoding="utf-8")

    result = validate_file(source, allowed_extensions=["txt"], max_size_bytes=100)
    assert result.valid
    assert result.sha256 == compute_sha256(source)
    assert result.mime_type == "text/plain"

    invalid = validate_file(source, allowed_extensions=[".pdf"])
    assert not invalid.valid


def test_local_connector(tmp_path: Path) -> None:
    source = tmp_path / "payload.bin"
    source.write_bytes(b"\x00rag")
    connector = LocalFileConnector()
    assert connector.read(source) == b"\x00rag"


@pytest.mark.parametrize(
    ("processor", "name", "content"),
    [
        (TextProcessor(), "sample.txt", "Plain text document"),
        (MarkdownProcessor(), "sample.md", "# Heading\n\nBody"),
        (
            HtmlProcessor(),
            "sample.html",
            "<html><title>Example</title><body><h1>Hello</h1></body></html>",
        ),
    ],
)
def test_text_family_processors(tmp_path: Path, processor, name: str, content: str) -> None:
    source = tmp_path / name
    source.write_text(content, encoding="utf-8")
    document = processor.process(source)
    assert document.text
    assert document.metadata.source == str(source)
    assert document.metadata.sha256 == compute_sha256(source)


def test_csv_processor(tmp_path: Path) -> None:
    source = tmp_path / "people.csv"
    source.write_text("name,role\nAda,Engineer\n", encoding="utf-8")
    document = CsvProcessor().process(source)
    assert document.tables[0].headers == ["name", "role"]
    assert document.tables[0].rows == [["Ada", "Engineer"]]


def test_json_xml_processors(tmp_path: Path) -> None:
    json_file = tmp_path / "config.json"
    json_file.write_text('{"enabled": true, "count": 3}', encoding="utf-8")
    json_document = JsonProcessor().process(json_file)
    assert json_document.structured[0].data["enabled"] is True

    xml_file = tmp_path / "config.xml"
    xml_file.write_text('<root><item id="1">Alpha</item></root>', encoding="utf-8")
    xml_document = XmlProcessor().process(xml_file)
    assert "Alpha" in xml_document.text


def test_image_metadata_without_ocr(tmp_path: Path) -> None:
    source = tmp_path / "diagram.png"
    with Image.new("RGB", (37, 19), "white") as image:
        image.save(source)
    document = ImageProcessor().process(source)
    assert document.images[0].width == 37
    assert document.images[0].height == 19


def test_registry_processes_by_extension(tmp_path: Path) -> None:
    source = tmp_path / "notes.txt"
    source.write_text("Registry text", encoding="utf-8")
    registry = ProcessorRegistry()
    registry.register(TextProcessor(), extensions=[".txt"])
    document = registry.ingest(source)
    assert document.text == "Registry text"


def test_missing_registry_processor(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="No processor"):
        ProcessorRegistry().process(tmp_path / "unknown.xyz")


def test_public_url_validation_blocks_loopback() -> None:
    with pytest.raises(ValueError, match="blocked|could not be resolved"):
        validate_public_http_url("http://127.0.0.1/private")


def test_docx_fallback_and_pdf_optional(tmp_path: Path) -> None:
    docx = tmp_path / "missing.docx"
    docx.write_bytes(b"not a real docx")
    document = DocxProcessor().process(docx)
    assert document.text == ""

    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    document = PdfProcessor().process(pdf)
    assert document.metadata.mime_type == "application/pdf"


def test_structural_analysis() -> None:
    document = TextProcessor().process(Path(__file__))
    analysis = analyze_document(document)
    assert analysis["character_count"] > 0
    enriched = analyze_structure(document)
    assert enriched.metadata.extra["structural_analysis"]["word_count"] > 0


def test_parsing_engine_docx_schema_and_provenance(tmp_path: Path) -> None:
    pytest.importorskip("docx")
    from docx import Document as DocxDocument

    source = tmp_path / "policy.docx"
    package = DocxDocument()
    package.add_heading("Leave Policy", level=1)
    package.add_paragraph("Employees receive annual leave.")
    table = package.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Category"
    table.rows[0].cells[1].text = "Days"
    table.rows[1].cells[0].text = "Permanent"
    table.rows[1].cells[1].text = "24"
    package.save(source)

    document = DocumentParsingEngine().parse(source)
    assert document.metadata.extra["extraction_status"] == "success"
    assert document.metadata.extra["parser_used"] == "DocxProcessor"
    assert document.tables[0].headers == ["Category", "Days"]
    assert all(item.provenance.get("document") for item in document.content)


def test_parsing_engine_xlsx_preserves_worksheet_and_formula(tmp_path: Path) -> None:
    pytest.importorskip("openpyxl")
    from openpyxl import Workbook

    source = tmp_path / "finance.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Finance"
    sheet.append(["Name", "Amount"])
    sheet.append(["Revenue", 100])
    sheet.append(["Tax", "=B3*0.2"])
    workbook.save(source)

    document = DocumentParsingEngine().parse(source)
    table = document.tables[0]
    assert table.name == "Finance"
    assert table.headers == ["Name", "Amount"]
    assert table.metadata["formulas"]["B3"] == "=B3*0.2"


def test_format_detector_and_unsupported_extension(tmp_path: Path) -> None:
    source = tmp_path / "not-a-pdf.pdf"
    source.write_text("plain text", encoding="utf-8")

    detected_type, detected_mime = FormatDetector().detect(source)
    assert detected_type == "pdf"
    assert detected_mime == "application/pdf"
    document = DocumentParsingEngine().parse(source)
    assert document.metadata.extra["extraction_status"] == "failed"

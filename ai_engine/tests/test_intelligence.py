from enterprise_rag_ai.ingestion import (
    Document,
    DocumentMetadata,
    ImageContent,
    IntelligenceConfig,
    RelationshipType,
    TableContent,
    TextContent,
    structure_document,
)


def test_hierarchical_sections_and_metadata() -> None:
    document = Document(
        metadata=DocumentMetadata(
            source="/documents/handbook.pdf",
            filename="handbook.pdf",
            title="Employee Handbook",
            extra={
                "tenant_id": "tenant-a",
                "source_id": "source-1",
                "document_version": "2026-01",
                "access_control": {"groups": ["employees"]},
            },
        )
    )
    document.content = [
        TextContent(
            text="1. Leave Policy",
            metadata={"heading": True, "style": "Heading 1"},
            extraction_method="python-docx",
            page_number=1,
        ),
        TextContent(text="Employees may request leave.", page_number=1),
        TextContent(
            text="1.1 Casual Leave",
            metadata={"heading": True, "style": "Heading 2"},
            page_number=2,
        ),
        TextContent(text="Casual leave is available for short absences.", page_number=2),
    ]

    result = structure_document(document)

    assert result.document_id == document.id
    assert result.tenant_id == "tenant-a"
    assert result.document_version == "2026-01"
    assert [section.heading for section in result.sections] == [
        "Employee Handbook",
        "1. Leave Policy",
        "1.1 Casual Leave",
    ]
    leave = result.sections[1]
    casual = result.sections[2]
    assert casual.parent_id == leave.id
    assert casual.section_path == ["1. Leave Policy", "1.1 Casual Leave"]
    assert all(element.metadata.tenant_id == "tenant-a" for element in result.elements)
    assert all(element.metadata.document_version == "2026-01" for element in result.elements)
    assert result.metrics.sections_detected == 3
    assert result.metrics.elements_classified == 4


def test_document_without_headings_uses_root_and_semantic_chunks() -> None:
    document = Document(metadata=DocumentMetadata(filename="notes.txt"))
    document.content = [
        TextContent(text="First plain paragraph.", page_number=1),
        TextContent(text="Second plain paragraph. Refer to Section 4.2.", page_number=1),
    ]

    result = structure_document(
        document,
        IntelligenceConfig(parent_chunk_chars=300, child_chunk_chars=40, chunk_overlap_chars=5),
    )

    assert len(result.sections) == 1
    assert result.sections[0].heading_level == 0
    assert result.elements[1].cross_references == ["4.2"]
    assert any(chunk.chunk_type == "parent" for chunk in result.chunks)
    assert any(chunk.chunk_type == "child" for chunk in result.chunks)
    assert all(chunk.parent_chunk_id is not None for chunk in result.chunks if chunk.chunk_type == "child")
    assert any(
        relationship.relationship_type == RelationshipType.REFERENCES
        for relationship in result.relationships
    )


def test_table_preserves_headers_rows_and_page_provenance() -> None:
    document = Document(metadata=DocumentMetadata(filename="budget.pdf"))
    table = TableContent(
        name="Department Budget",
        headers=["Department", "Budget", "Expenditure"],
        rows=[["HR", "10L", "7L"], ["Engineering", "50L", "42L"]],
        page_number=3,
        extraction_method="pymupdf.find_tables",
        provenance={"document": "/budget.pdf", "page_number": 3},
    )
    document.tables.append(table)
    document.content = [table]

    result = structure_document(document)

    table_element = next(element for element in result.elements if element.element_type == "table")
    assert table_element.table is not None
    assert table_element.table["headers"] == ["Department", "Budget", "Expenditure"]
    assert table_element.table["rows"][0] == ["HR", "10L", "7L"]
    assert table_element.metadata.page_number == 3
    assert "Department | Budget | Expenditure" in table_element.text
    assert result.metrics.tables_processed == 1
    assert any("Engineering" in chunk.text for chunk in result.chunks)


def test_image_caption_relationship_and_ambiguous_reference_marking() -> None:
    document = Document(metadata=DocumentMetadata(filename="report.pdf"))
    document.content = [
        TextContent(text="Figure 1: Leave request workflow", page_number=4),
        ImageContent(
            path="/objects/workflow.png",
            alt_text="Leave request workflow",
            page_number=4,
            extraction_method="pymupdf",
        ),
        TextContent(text="As mentioned above, these employees follow this process.", page_number=4),
    ]

    result = structure_document(document)

    image = next(element for element in result.elements if element.element_type == "image")
    assert image.image["path"] == "/objects/workflow.png"
    assert any(
        relationship.relationship_type == RelationshipType.DESCRIBES
        and relationship.target_id == image.id
        for relationship in result.relationships
    )
    ambiguous = next(
        element for element in result.elements
        if "As mentioned above" in element.text
    )
    assert ambiguous.unresolved_references


def test_malformed_element_is_reported_without_crashing_document() -> None:
    document = Document(metadata=DocumentMetadata(filename="malformed.bin"))
    document.content = [
        TextContent(text="Valid text"),
        object(),
    ]

    result = structure_document(document)

    assert result.metrics.elements_classified == 1
    assert result.metrics.validation_failures == 1
    assert result.errors[0].error_type
    assert result.errors[0].element_id is None

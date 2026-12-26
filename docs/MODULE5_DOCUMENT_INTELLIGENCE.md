# Module 5: Document Intelligence and Structural Representation

## Architecture

Module 5 consumes the canonical `Document` contract produced by Module 4 parsing processors. It is implemented in `enterprise_rag_ai.ingestion.intelligence` and has no dependency on a vector database or retrieval provider.

Processing flow:

```text
Module 4 Document
  -> heading and element classification
  -> hierarchical sections
  -> metadata inheritance
  -> table/image/context relationships
  -> semantic parent/child chunks
  -> StructuredDocument
```

## Components

- `DocumentIntelligenceEngine`: end-to-end transformation and partial-failure handling.
- `IntelligenceConfig`: environment-configurable chunk, hierarchy, and context settings.
- `StructuredDocument`: top-level module output contract.
- `DocumentSection`: hierarchical section with parent and child IDs.
- `StructuralElement`: classified source element with provenance and preceding/succeeding references.
- `StructuralChunk`: parent or child chunk with source element and section references.
- `DocumentRelationship`: extensible source-to-target relationship graph.
- `ProcessingMetrics` and `ProcessingError`: observability and partial-processing results.

## Input

Module 5 accepts `enterprise_rag_ai.ingestion.Document`, the existing Module 4 canonical output.

```python
from enterprise_rag_ai.ingestion import (
    DocumentParsingEngine,
    DocumentIntelligenceEngine,
)

document = DocumentParsingEngine().parse("employee_handbook.pdf")
structured = DocumentIntelligenceEngine().process(document)
```

The convenience integration method is:

```python
document, structured = DocumentParsingEngine().parse_and_structure(
    "employee_handbook.pdf"
)
```

## Output Example

```json
{
  "schema_version": "1.0",
  "document_id": "document-1",
  "tenant_id": "tenant-a",
  "document_version": "2026-01",
  "sections": [
    {
      "heading": "Employee Handbook",
      "heading_level": 0,
      "child_ids": ["section-1"]
    }
  ],
  "elements": [
    {
      "element_type": "heading",
      "text": "1. Leave Policy",
      "metadata": {
        "page_number": 1,
        "section_path": ["1. Leave Policy"]
      }
    }
  ],
  "relationships": [
    {
      "source_id": "section-1",
      "target_id": "element-1",
      "relationship_type": "CONTAINS",
      "resolved": true
    }
  ],
  "chunks": [
    {
      "chunk_type": "parent",
      "text": "Leave policy context...",
      "child_chunk_ids": ["chunk-2"]
    }
  ]
}
```

## Heading Detection

The engine uses parser style metadata, HTML heading names, Markdown markers, numbering patterns, and uppercase/short-line heuristics. It does not require an external NLP or LLM service. Documents without headings remain a root-level section and receive stable fallback chunking.

## Tables and Multimodal Elements

Tables retain headers, rows, extraction provenance, page numbers, and text representations. Each row remains understandable as header-prefixed text. Images retain paths and metadata and are related to adjacent caption-like text when confidence is indicated. OCR, image, table, and text elements remain represented by the original `Document` contract.

## Chunking

Parent chunks represent a section's larger context. Child chunks are bounded, deterministic sections and long paragraphs split at sentence boundaries where possible. Chunk overlap is configurable and child chunks retain `parent_chunk_id`, section, element, source element, page, and tenant references.

## Configuration

Environment variables:

| Variable | Default | Purpose |
|---|---:|---|
| `RAG_PARENT_CHUNK_CHARS` | 2400 | Maximum approximate parent chunk size |
| `RAG_CHILD_CHUNK_CHARS` | 900 | Maximum approximate child chunk size |
| `RAG_CHUNK_OVERLAP_CHARS` | 120 | Approximate overlap |
| `RAG_MAX_HIERARCHY_DEPTH` | 12 | Maximum section nesting depth |
| `RAG_HEADING_DETECTION_THRESHOLD` | 0.65 | Reserved heading confidence threshold |
| `RAG_PRESERVE_CONTEXT` | true | Enable contextual relationship processing |
| `RAG_DETECT_AMBIGUOUS_REFERENCES` | true | Mark unresolved deictic and section references |

## Error Handling

Malformed parser elements are skipped independently. The output includes `errors`, `validation_failures`, and metrics for observability. Parser-level extraction failures remain in Module 4 metadata and are not silently rewritten.

## Relationship Types

Supported relationships include `PARENT_OF`, `CHILD_OF`, `REFERENCES`, `RELATED_TO`, `PRECEDES`, `FOLLOWS`, `DESCRIBES`, `VERSION_OF`, and `CONTAINS`. Unresolved section references use an explicit unresolved relationship record instead of inventing a target.

## Security and Versioning

Tenant and access-control metadata are copied into element and chunk metadata. Access-control metadata is preserved only as data; it is not authorization enforcement. Document version identifiers are retained and version-aware relationships can be added through the extensible relationship model.

## Testing

Run the AI engine suite:

```powershell
cd ai_engine
python -m pytest tests/test_intelligence.py tests/test_ingestion.py -q
```

Lint:

```powershell
python -m ruff check src tests
```

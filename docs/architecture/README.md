# Initial architecture

This repository is a monorepo with distinct frontend, API, AI engine, worker, integration, and infrastructure boundaries. The backend owns HTTP concerns and will delegate AI work to the independently testable `ai_engine` package; it must not contain RAG implementation. Repositories, SQLAlchemy models, and Pydantic schemas remain separate.

Document ingestion is an offline AI-engine concern, separate from online query processing. LangGraph orchestration belongs in `workflows/`, not inside individual retrieval or ingestion components. Background tasks and scheduled synchronization belong in `workers/`, while external-system adapters belong in `integrations/`.

The folder boundaries reserve space for tenant-aware access, dense and sparse retrieval, hybrid search, reranking, STAIR, evaluation, and observability without implementing those capabilities in the scaffold.

## Module 4 document parsing

Module 4 converts already-ingested local files into canonical `Document` models. It remains downstream of
connectors and upload intake and upstream of embedding, chunking, retrieval, and LLM generation.

`DocumentParsingEngine` validates the file size and routes it through `ProcessorRegistry`.
`FormatDetector` checks PDF, PNG, JPEG, GIF, TIFF, and OOXML ZIP signatures. Parsers produce canonical text,
table, image, and structured elements with document IDs and source provenance.

```mermaid
flowchart LR
    A[Module 3 ingested file] --> B[Size and file validation]
    B --> C[Format and signature detection]
    C --> D[Processor registry]
    D --> E1[PDF]
    D --> E2[DOCX]
    D --> E3[XLSX]
    D --> E4[PPTX]
    D --> E5[HTML and text]
    D --> E6[Images]
    E1 --> F[Canonical extraction document]
    E2 --> F
    E3 --> F
    E4 --> F
    E5 --> F
    E6 --> F
    F --> G[Module 5 consumers]
```

PyMuPDF is preferred for PDF text extraction and low-text page detection; PyPDF2 remains a fallback.
python-docx, openpyxl, python-pptx, Pillow, and BeautifulSoup provide OOXML/HTML/image support.
Tesseract is optional and is exposed through `TesseractOcrEngine`; it is not invoked when native text is available.
PDF table extraction uses PyMuPDF's geometry-aware `Page.find_tables()` and preserves each page reference;
it detects visible table boundaries, but cannot infer a table reliably from ordinary prose or loosely aligned
text with no row/column structure. HTML, Markdown, DOCX, PPTX, and PDF hyperlinks are emitted as canonical
`LinkContent` with their displayed text, target, extraction method, and source location. Only HTTP(S),
`mailto:`, `tel:`, and relative targets are retained; script, data, file, and credential-bearing web URLs are
excluded. The test UI only activates safe absolute HTTP(S)/mailto/tel links.

Environment settings:

- `RAG_DOCUMENT_MAX_BYTES` (default `104857600`)
- `RAG_DOCUMENT_TIMEOUT_SECONDS` (accepted for configuration; parser-level timeout enforcement is deployment-dependent)
- `RAG_OCR_LANGUAGES` (default `eng`)
- `RAG_OCR_MIN_CONFIDENCE` (default `60`)

Install document extras with:

```powershell
python -m pip install -e "ai_engine[documents,tables,images]"
```

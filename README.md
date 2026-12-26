# Enterprise RAG Platform

An enterprise-oriented monorepo for a multi-tenant retrieval-augmented generation platform. It includes a tenant-scoped ingestion gateway, canonical extraction models, modular processors, source connectors, worker interfaces, and local infrastructure. Authentication, full VLM deployment, and downstream retrieval indexing remain deployment responsibilities.

## Architecture

The platform is split into independently maintainable components:

- **`frontend/`** — Next.js and TypeScript application shell.
- **`backend/`** — FastAPI application boundary, with separate locations for routes, schemas, models, repositories, and services. It does not own RAG implementation.
- **`ai_engine/`** — Python package boundary for future ingestion, retrieval, query processing, workflows, evaluation, and fine-tuning experiments.
- **`workers/`** — Optional Celery tasks for ingestion, retries, source reconciliation, and scheduled sync.
- **`integrations/`** — Reusable source connectors for local files, URLs, S3, PostgreSQL, MongoDB, REST APIs, Google Drive, SharePoint, and Confluence.
- **`infrastructure/`** — Infrastructure configuration reserved for future Docker, identity, proxy, and monitoring extensions.
- **`scripts/`** — Development and database utility script location.
- **`docs/`** — Architecture, API, learning notes, research references, and technical decisions.
- **`.github/`** — CI workflow location.

The implemented ingestion boundary preserves canonical content and provenance independently of downstream retrieval. Dense and sparse search, hybrid retrieval, reranking, STAIR, LangGraph, fine-tuning, access-control providers, and observability integrations can consume this output later.

## Technology

- Frontend: Next.js, React, TypeScript
- Backend: Python 3.11+, FastAPI, Pydantic, SQLAlchemy, Alembic
- Optional AI dependencies: LangChain, LangGraph, Qdrant client, BM25
- Optional worker dependencies: Celery, Redis, Flower, MinIO client
- Local infrastructure: PostgreSQL, Redis, Qdrant, MinIO; Ollama is opt-in

PyTorch, Transformers, Docling, PEFT, and vLLM are intentionally excluded from the initial installation. Add them only in purpose-specific environments when future experiments require them.

## Getting started

1. Copy `.env.example` to `.env` and replace the development placeholders as needed. Do not commit `.env`.
2. Create and install the backend environment:

   ```powershell
   python -m venv backend\.venv
   backend\.venv\Scripts\python -m pip install -e "backend[dev]"
   ```

   Add the optional worker and connector dependencies when needed:

   ```powershell
      backend\.venv\Scripts\python -m pip install -e "backend[workers]"
      backend\.venv\Scripts\python -m pip install -e "integrations[all]" -e "workers[redis]"
   ```

      The integrations and workers packages have no required third-party dependencies. Install only the connector extras needed (`integrations[s3]`, `integrations[postgres]`, or `integrations[mongodb]`) and `workers[celery]` if Redis is not used.

3. Install and start the frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

4. Start the local data services when Docker Desktop is running:

   ```powershell
   docker compose up -d
   ```

   Ollama is excluded from the default startup. To start it explicitly, run `docker compose --profile local-llm up -d ollama`.

The backend entry point is `backend/src/enterprise_rag_api/main.py`. It exposes tenant-scoped document, URL, source synchronization, job retry/status, metadata, and deletion endpoints. Worker task handlers are injected as environment-only `module:callable` paths (`RAG_INGESTION_HANDLER` and `RAG_RECONCILIATION_HANDLER`) to keep processing and persistence outside the worker/integration boundaries. Connector configuration passed to tasks must not contain credentials.

Start a worker with `celery -A enterprise_rag_workers.celery_app:celery_app worker --loglevel=INFO`. Set `CELERY_BROKER_URL` or `REDIS_URL` to enable a broker; with no broker configured tasks run eagerly in-process. To enable periodic sync, set `SOURCE_SYNC_INTERVAL_SECONDS` and `RAG_SCHEDULED_SOURCES` to a JSON array of `{ "connector_type": "...", "connector_config": {...} }` entries. Connector cloud/API access is implemented against documented REST/API surfaces but is not live-verified; providers expose this limitation in `live_status`.

The AI engine is separately installable from `ai_engine/` and has its own test dependency group.

## Development status

**Ingestion foundation implemented.** Upload validation, duplicate detection, tenant-scoped persistence, object storage, processor registry, web protections, source connectors, worker/reconciliation interfaces, and tests are present. Optional document/VLM/ASR dependencies require deployment-specific installation. Live provider credentials and ClamAV integration remain unverified.

**Module 5 document intelligence implemented.** It adds heading and section detection, hierarchical Pydantic structures, metadata inheritance, parent/child semantic chunks, table/image context relationships, cross-reference tracking, provenance, tenant metadata, structured errors, and processing metrics. See [docs/MODULE5_DOCUMENT_INTELLIGENCE.md](docs/MODULE5_DOCUMENT_INTELLIGENCE.md).

See [docs/architecture/README.md](docs/architecture/README.md) for the initial architecture note.

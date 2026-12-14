# Enterprise RAG Platform

An enterprise-oriented monorepo foundation for a multi-tenant retrieval-augmented generation platform. This repository establishes component boundaries and a local development environment; it intentionally contains no RAG pipeline, application business logic, authentication, database operations, or AI workflows.

## Architecture

The platform is split into independently maintainable components:

- **`frontend/`** — Next.js and TypeScript application shell.
- **`backend/`** — FastAPI application boundary, with separate locations for routes, schemas, models, repositories, and services. It does not own RAG implementation.
- **`ai_engine/`** — Python package boundary for future ingestion, retrieval, query processing, workflows, evaluation, and fine-tuning experiments.
- **`workers/`** — Python package boundary for future asynchronous tasks and scheduled synchronization.
- **`integrations/`** — Python package boundary for external systems such as Google Drive and SharePoint.
- **`infrastructure/`** — Infrastructure configuration reserved for future Docker, identity, proxy, and monitoring extensions.
- **`scripts/`** — Development and database utility script location.
- **`docs/`** — Architecture, API, learning notes, research references, and technical decisions.
- **`.github/`** — CI workflow location.

The intended design supports future multi-tenant retrieval, dense and sparse search, hybrid retrieval, reranking, structure-aware retrieval (STAIR), LangChain/LangGraph, fine-tuning experiments, scheduled synchronization, access control, evaluation, and observability. These capabilities are not implemented in this scaffolding phase.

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

   Add the optional AI and worker dependency groups when needed:

   ```powershell
   backend\.venv\Scripts\python -m pip install -e "backend[ai,workers]"
   ```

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

The backend entry point is `backend/src/enterprise_rag_api/main.py`; no business endpoints are defined at this stage.
The AI engine is separately installable from `ai_engine/` and has its own test dependency group.

## Development status

**Scaffolding only.** Package boundaries, configuration, and minimal application shells are established. There are no implemented API features, authentication flows, database schemas or operations, RAG components, worker tasks, integrations, or AI workflows. The next learning phase can begin with RAG fundamentals.

See [docs/architecture/README.md](docs/architecture/README.md) for the initial architecture note.

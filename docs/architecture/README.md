# Initial architecture

This repository is a monorepo with distinct frontend, API, AI engine, worker, integration, and infrastructure boundaries. The backend owns HTTP concerns and will delegate AI work to the independently testable `ai_engine` package; it must not contain RAG implementation. Repositories, SQLAlchemy models, and Pydantic schemas remain separate.

Document ingestion is an offline AI-engine concern, separate from online query processing. LangGraph orchestration belongs in `workflows/`, not inside individual retrieval or ingestion components. Background tasks and scheduled synchronization belong in `workers/`, while external-system adapters belong in `integrations/`.

The folder boundaries reserve space for tenant-aware access, dense and sparse retrieval, hybrid search, reranking, STAIR, evaluation, and observability without implementing those capabilities in the scaffold.

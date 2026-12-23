# ADR-0001: Ingestion Boundaries

## Status

Accepted

## Context

The repository starts as a monorepo scaffold. Ingestion is an expensive offline concern, but the API gateway must provide tenant-aware registration and status operations.

## Decision

- The AI engine owns canonical schemas and processors.
- The backend owns HTTP APIs, persistence, and object-storage coordination.
- Workers own task execution and scheduling.
- Integrations own external source adapters.
- The vector database remains outside ingestion and may consume canonical output later.

## Consequences

This preserves independent testability and avoids coupling extraction to online retrieval or embedding.

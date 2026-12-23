# Backend API

The backend owns the tenant-scoped ingestion registry, HTTP API, and object-storage coordination. Document extraction and source synchronization remain worker responsibilities.

## Configuration

- `DATABASE_URL` selects the SQLAlchemy database. It defaults to local SQLite for development; set it to a PostgreSQL `postgresql+psycopg://...` URL in production.
- Run `alembic -c alembic.ini upgrade head` from `backend/` to apply schema migrations. SQLite development can create its schema automatically; PostgreSQL startup leaves schema changes to Alembic.
- `RAG_STORAGE_BACKEND` accepts `filesystem` (default), `memory`, or `minio`. MinIO settings accept the standard `MINIO_ENDPOINT`, `MINIO_BUCKET`, `MINIO_ROOT_USER`, and `MINIO_ROOT_PASSWORD` variables. Install `.[storage]` to enable MinIO.
- Set `REDIS_URL` to enable the optional Redis job-ID notification list. The SQL ingestion-job table remains the durable registry. Install `.[queue]` to enable Redis.

## Ingestion endpoints

All endpoints are under `/api/v1`:

- `POST /ingestion/upload` stores a multipart file, document version, audit entry, and queued job.
- `POST /ingestion/url` registers an HTTP(S) URL and queues ingestion.
- `POST /sources` registers a source; `POST /sources/{source_id}/sync` queues a source sync.
- `GET /ingestion/jobs/{job_id}` reads status; `POST /ingestion/jobs/{job_id}/retry` retries a failed job.
- `GET /documents` lists tenant documents; `PATCH /documents/{document_id}/metadata` updates metadata; `DELETE /documents/{document_id}` soft-deletes the record and removes stored objects.

`X-Tenant-ID` selects the tenant scope and `X-Actor-ID` supplies the audit actor. These headers are context only, not authentication or authorization; deployments must enforce authenticated tenant membership at the gateway.

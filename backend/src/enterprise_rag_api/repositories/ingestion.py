"""Persistence operations for tenant-scoped ingestion resources."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from enterprise_rag_api.db.models import (
    AuditRecord,
    Document,
    IngestionJob,
    Source,
    Tenant,
)


class IngestionRepository:
    def __init__(self, session: Session):
        self.session = session

    def ensure_tenant(self, tenant_id: str) -> Tenant:
        tenant = self.session.get(Tenant, tenant_id)
        if tenant is None:
            tenant = Tenant(id=tenant_id, name=tenant_id)
            self.session.add(tenant)
            self.session.flush()
        return tenant

    def get_document(self, tenant_id: str, document_id: str) -> Document | None:
        return self.session.scalar(
            select(Document).where(
                Document.tenant_id == tenant_id,
                Document.id == document_id,
                Document.deleted_at.is_(None),
            )
        )

    def get_job(self, tenant_id: str, job_id: str) -> IngestionJob | None:
        return self.session.scalar(
            select(IngestionJob).where(
                IngestionJob.tenant_id == tenant_id,
                IngestionJob.id == job_id,
            )
        )

    def get_source(self, tenant_id: str, source_id: str) -> Source | None:
        return self.session.scalar(
            select(Source).where(
                Source.tenant_id == tenant_id,
                Source.id == source_id,
            )
        )

    def list_documents(self, tenant_id: str, limit: int, offset: int) -> tuple[list[Document], int]:
        predicates = (Document.tenant_id == tenant_id, Document.deleted_at.is_(None))
        items = list(
            self.session.scalars(
                select(Document)
                .where(*predicates)
                .order_by(Document.updated_at.desc(), Document.id)
                .limit(limit)
                .offset(offset)
            )
        )
        total = self.session.scalar(select(func.count()).select_from(Document).where(*predicates))
        return items, int(total or 0)

    def add_audit(
        self,
        tenant_id: str,
        actor: str,
        action: str,
        target_type: str,
        target_id: str,
        details: dict | None = None,
    ) -> AuditRecord:
        record = AuditRecord(
            tenant_id=tenant_id,
            actor=actor,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
        )
        self.session.add(record)
        return record

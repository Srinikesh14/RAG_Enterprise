"""FastAPI dependencies for database sessions and ingestion services."""

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from enterprise_rag_api.services.ingestion import IngestionService


def get_session(request: Request) -> Generator[Session, None, None]:
    with Session(request.app.state.engine) as session:
        yield session


def get_tenant_id(
    x_tenant_id: str = Header(default="default", alias="X-Tenant-ID", min_length=1, max_length=128),
) -> str:
    tenant_id = x_tenant_id.strip()
    if not tenant_id:
        raise HTTPException(status_code=422, detail="Tenant ID must not be blank")
    return tenant_id


def get_actor_id(
    x_actor_id: str = Header(default="api", alias="X-Actor-ID", max_length=255),
) -> str:
    return x_actor_id.strip() or "api"


SessionDependency = Annotated[Session, Depends(get_session)]


def get_ingestion_service(request: Request, session: SessionDependency) -> IngestionService:
    return IngestionService(
        session=session,
        storage=request.app.state.storage,
        dispatcher=request.app.state.dispatcher,
        max_upload_bytes=request.app.state.settings.max_upload_bytes,
    )

"""FastAPI application factory for the Enterprise RAG Platform."""

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from enterprise_rag_api.api.routes.ingestion import router as ingestion_router
from enterprise_rag_api.core.config import Settings, get_settings
from enterprise_rag_api.core.exceptions import ConflictError, NotFoundError
from enterprise_rag_api.db.base import Base
from enterprise_rag_api.db.session import create_database_engine, get_database_engine
from enterprise_rag_api.services.dispatch import build_dispatcher
from enterprise_rag_api.services.storage import build_storage


def create_app(
    *,
    settings: Settings | None = None,
    engine: Engine | None = None,
    storage: Any | None = None,
    dispatcher: Any | None = None,
) -> FastAPI:
    """Create an application with replaceable infrastructure for tests and deployments."""
    app_settings = settings or get_settings()
    database_engine = engine or (
        create_database_engine(app_settings.database_url)
        if settings is not None
        else get_database_engine()
    )
    should_create_schema = app_settings.auto_create_schema
    if should_create_schema is None:
        should_create_schema = database_engine.url.get_backend_name() == "sqlite"

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if should_create_schema:
            Base.metadata.create_all(bind=database_engine)
        yield

    app = FastAPI(
        title="Enterprise RAG Platform API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    app.state.settings = app_settings
    app.state.engine = database_engine
    app.state.storage = storage if storage is not None else build_storage(app_settings)
    app.state.dispatcher = dispatcher if dispatcher is not None else build_dispatcher(app_settings)
    app.include_router(ingestion_router, prefix="/api/v1")

    @app.exception_handler(NotFoundError)
    async def handle_not_found(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ConflictError)
    async def handle_conflict(_: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    return app


app = create_app()

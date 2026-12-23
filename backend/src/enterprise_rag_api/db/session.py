"""SQLAlchemy engine and request-scoped sessions."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session


def create_database_engine(database_url: str) -> Engine:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


@lru_cache
def get_database_engine() -> Engine:
    from enterprise_rag_api.core.config import get_settings

    return create_database_engine(get_settings().database_url)


def session_for_engine(engine: Engine) -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session

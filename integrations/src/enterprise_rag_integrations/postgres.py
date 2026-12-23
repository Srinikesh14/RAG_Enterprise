"""Read-only PostgreSQL connector (requires the optional psycopg dependency)."""

from __future__ import annotations

import json
from typing import Any

from enterprise_rag_integrations.base import Connector, SourceDocument, required_env


class PostgreSQLConnector(Connector):
    """Run a trusted, read-only SELECT query and map each row to a source document."""

    name = "postgres"

    def __init__(
        self,
        query: str,
        *,
        connection_env: str = "POSTGRES_CONNECTOR_URL",
        id_column: str = "id",
        content_column: str = "content",
        title_column: str = "title",
        max_rows: int = 1000,
    ) -> None:
        normalized = query.lstrip().lower()
        if not (normalized.startswith("select ") or normalized.startswith("with ")):
            raise ValueError("PostgreSQL connector accepts only SELECT or WITH queries")
        self.query = query
        self.connection_env = connection_env
        self.id_column = id_column
        self.content_column = content_column
        self.title_column = title_column
        self.max_rows = max_rows

    def fetch(self) -> list[SourceDocument]:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL connector requires the optional 'psycopg' dependency"
            ) from exc

        connection_string = required_env(self.connection_env)
        with psycopg.connect(
            connection_string,
            options="-c default_transaction_read_only=on",
        ) as connection:
            cursor = connection.execute(self.query)
            columns = [column.name for column in cursor.description]
            rows = cursor.fetchmany(self.max_rows)
        documents: list[SourceDocument] = []
        for index, row in enumerate(rows):
            item = dict(zip(columns, row, strict=True))
            identifier: Any = item.get(self.id_column, index)
            content = item.get(self.content_column, "")
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False, default=str)
            documents.append(
                SourceDocument(
                    source_id=str(identifier),
                    uri=f"postgres://{self.connection_env}/{identifier}",
                    title=str(item.get(self.title_column, identifier)),
                    content=content,
                    metadata={
                        key: value for key, value in item.items() if key != self.content_column
                    },
                )
            )
        return documents

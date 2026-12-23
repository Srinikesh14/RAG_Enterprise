"""MongoDB connector (requires the optional pymongo dependency)."""

from __future__ import annotations

import json
from typing import Any

from enterprise_rag_integrations.base import Connector, SourceDocument, required_env


class MongoDBConnector(Connector):
    """Read documents from one MongoDB collection using an environment-only URI."""

    name = "mongodb"

    def __init__(
        self,
        database: str,
        collection: str,
        *,
        uri_env: str = "MONGODB_URI",
        id_field: str = "_id",
        content_field: str = "content",
        title_field: str = "title",
        max_documents: int = 1000,
    ) -> None:
        self.database = database
        self.collection = collection
        self.uri_env = uri_env
        self.id_field = id_field
        self.content_field = content_field
        self.title_field = title_field
        self.max_documents = max_documents

    def fetch(self) -> list[SourceDocument]:
        try:
            from pymongo import MongoClient
        except ImportError as exc:
            raise RuntimeError(
                "MongoDB connector requires the optional 'pymongo' dependency"
            ) from exc

        with MongoClient(required_env(self.uri_env), serverSelectionTimeoutMS=5000) as client:
            rows = list(client[self.database][self.collection].find({}, limit=self.max_documents))
        documents: list[SourceDocument] = []
        for index, item in enumerate(rows):
            identifier: Any = item.get(self.id_field, index)
            content: Any = item.get(self.content_field, "")
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False, default=str)
            documents.append(
                SourceDocument(
                    source_id=str(identifier),
                    uri=f"mongodb://{self.database}/{self.collection}/{identifier}",
                    title=str(item.get(self.title_field, identifier)),
                    content=content,
                    metadata={
                        key: value for key, value in item.items() if key != self.content_field
                    },
                )
            )
        return documents

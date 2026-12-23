"""Generic read-only JSON REST API connector."""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from enterprise_rag_integrations.base import Connector, SourceDocument


class RestApiConnector(Connector):
    """Fetch JSON records from a configured endpoint; bearer credentials come from env."""

    name = "rest_api"

    def __init__(
        self,
        endpoint: str,
        *,
        token_env: str | None = None,
        id_field: str = "id",
        content_field: str = "content",
        title_field: str = "title",
        timeout: float = 10,
        max_bytes: int = 2_000_000,
    ) -> None:
        if urlparse(endpoint).scheme not in {"http", "https"}:
            raise ValueError("REST endpoint must use HTTP or HTTPS")
        self.endpoint = endpoint
        self.token_env = token_env
        self.id_field = id_field
        self.content_field = content_field
        self.title_field = title_field
        self.timeout = timeout
        self.max_bytes = max_bytes

    def fetch(self) -> list[SourceDocument]:
        headers = {"Accept": "application/json"}
        token = os.getenv(self.token_env) if self.token_env else None
        if self.token_env and not token:
            raise RuntimeError(f"Required environment variable {self.token_env} is not set")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(self.endpoint, headers=headers)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = response.read(self.max_bytes + 1)
                if len(body) > self.max_bytes:
                    raise ValueError(f"REST response exceeds {self.max_bytes} bytes")
                payload = json.loads(body.decode("utf-8"))
        except (HTTPError, URLError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Unable to read REST endpoint {self.endpoint}: {exc}") from exc
        if isinstance(payload, dict):
            payload = payload.get("results", payload.get("items", [payload]))
        if not isinstance(payload, list):
            raise ValueError(
                "REST endpoint must return a JSON array or an object containing results/items"
            )
        documents: list[SourceDocument] = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                continue
            identifier = item.get(self.id_field, index)
            content: Any = item.get(self.content_field, "")
            if isinstance(content, (dict, list)):
                content = json.dumps(content, ensure_ascii=False)
            documents.append(
                SourceDocument(
                    source_id=str(identifier),
                    uri=f"{self.endpoint}#{identifier}",
                    title=str(item.get(self.title_field, identifier)),
                    content=str(content),
                    modified_at=str(item["modified_at"]) if item.get("modified_at") else None,
                    metadata={
                        key: value for key, value in item.items() if key != self.content_field
                    },
                )
            )
        return documents

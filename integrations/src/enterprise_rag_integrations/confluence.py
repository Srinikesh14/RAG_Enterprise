"""Confluence Cloud REST API connector using an environment-provided API token."""

from __future__ import annotations

import base64
from urllib.parse import urlencode, urljoin

from enterprise_rag_integrations.base import Connector, SourceDocument, required_env
from enterprise_rag_integrations.http import request_json
from enterprise_rag_integrations.web import html_to_text


class ConfluenceConnector(Connector):
    """Fetch Confluence pages via API v2; token creation and permissions remain external."""

    name = "confluence"
    live_status = (
        "mocked-live limitation: REST calls are implemented; cloud auth and tenant permissions "
        "are unverified"
    )

    def __init__(
        self,
        base_url: str,
        *,
        email_env: str = "CONFLUENCE_EMAIL",
        token_env: str = "CONFLUENCE_API_TOKEN",
        space_id: str | None = None,
        page_size: int = 100,
    ) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.email_env = email_env
        self.token_env = token_env
        self.space_id = space_id
        self.page_size = min(max(page_size, 1), 250)

    @property
    def headers(self) -> dict[str, str]:
        credentials = f"{required_env(self.email_env)}:{required_env(self.token_env)}".encode()
        token = base64.b64encode(credentials).decode("ascii")
        return {"Authorization": f"Basic {token}", "Accept": "application/json"}

    def fetch(self) -> list[SourceDocument]:
        params = {"limit": self.page_size, "body-format": "storage"}
        if self.space_id:
            params["space-id"] = self.space_id
        next_url = urljoin(self.base_url, f"wiki/api/v2/pages?{urlencode(params)}")
        documents: list[SourceDocument] = []
        while next_url:
            payload = request_json(next_url, headers=self.headers)
            for item in payload.get("results", []):
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                body = item.get("body", {})
                storage = body.get("storage", {}) if isinstance(body, dict) else {}
                html = str(storage.get("value", "")) if isinstance(storage, dict) else ""
                page_id = str(item["id"])
                documents.append(
                    SourceDocument(
                        source_id=page_id,
                        uri=str(
                            item.get("_links", {}).get(
                                "webui", f"{self.base_url}wiki/pages/{page_id}"
                            )
                        ),
                        title=str(item.get("title", page_id)),
                        content=html_to_text(html),
                        modified_at=item.get("version", {}).get("createdAt"),
                        metadata={"status": item.get("status"), "space_id": item.get("spaceId")},
                    )
                )
            next_path = payload.get("_links", {}).get("next")
            next_url = urljoin(self.base_url, next_path) if next_path else ""
        return documents

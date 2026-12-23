"""Google Drive API v3 connector using an environment-provided access token."""

from __future__ import annotations

from urllib.parse import quote, urlencode

from enterprise_rag_integrations.base import Connector, SourceDocument, required_env
from enterprise_rag_integrations.http import request_bytes, request_json


class GoogleDriveConnector(Connector):
    """Fetch Drive files; token refresh/OAuth onboarding is outside this package."""

    name = "google_drive"
    live_status = (
        "mocked-live limitation: API calls are implemented; OAuth refresh and tenant access "
        "are unverified"
    )
    api_root = "https://www.googleapis.com/drive/v3"
    native_google_mime = "application/vnd.google-apps."

    def __init__(
        self,
        *,
        token_env: str = "GOOGLE_DRIVE_ACCESS_TOKEN",
        folder_id: str | None = None,
        page_size: int = 100,
    ) -> None:
        self.token_env = token_env
        self.folder_id = folder_id
        self.page_size = min(max(page_size, 1), 1000)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {required_env(self.token_env)}"}

    def fetch(self) -> list[SourceDocument]:
        documents: list[SourceDocument] = []
        page_token: str | None = None
        while True:
            query: dict[str, str | int] = {
                "pageSize": self.page_size,
                "fields": "nextPageToken,files(id,name,mimeType,modifiedTime,webViewLink)",
                "orderBy": "modifiedTime desc",
            }
            if self.folder_id:
                query["q"] = f"'{self.folder_id}' in parents and trashed = false"
            if page_token:
                query["pageToken"] = page_token
            payload = request_json(
                f"{self.api_root}/files?{urlencode(query)}",
                headers=self.headers,
            )
            for item in payload.get("files", []):
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                file_id = str(item["id"])
                mime_type = str(item.get("mimeType", ""))
                if mime_type.startswith(self.native_google_mime):
                    content_url = (
                        f"{self.api_root}/files/{quote(file_id, safe='')}/export?"
                        f"{urlencode({'mimeType': 'text/plain'})}"
                    )
                else:
                    content_url = (
                        f"{self.api_root}/files/{quote(file_id, safe='')}?"
                        f"{urlencode({'alt': 'media'})}"
                    )
                content, _ = request_bytes(content_url, headers=self.headers)
                documents.append(
                    SourceDocument(
                        source_id=file_id,
                        uri=str(item.get("webViewLink", content_url)),
                        title=str(item.get("name", file_id)),
                        content=content.decode("utf-8", errors="replace"),
                        modified_at=item.get("modifiedTime"),
                        metadata={"mime_type": mime_type},
                    )
                )
            page_token = payload.get("nextPageToken")
            if not page_token:
                break
        return documents

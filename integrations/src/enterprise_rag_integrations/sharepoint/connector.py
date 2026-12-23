"""SharePoint drive connector backed by the Microsoft Graph REST API."""

from __future__ import annotations

from urllib.parse import quote

from enterprise_rag_integrations.base import Connector, SourceDocument, required_env
from enterprise_rag_integrations.http import request_bytes, request_json


class SharePointConnector(Connector):
    """Enumerate and download files from a Graph drive using a pre-issued access token."""

    name = "sharepoint"
    live_status = (
        "mocked-live limitation: Graph calls are implemented; tenant consent and token "
        "acquisition are unverified"
    )
    api_root = "https://graph.microsoft.com/v1.0"

    def __init__(
        self,
        site_id: str,
        drive_id: str,
        *,
        token_env: str = "SHAREPOINT_ACCESS_TOKEN",
        folder_path: str = "",
        page_size: int = 100,
    ) -> None:
        self.site_id = site_id
        self.drive_id = drive_id
        self.token_env = token_env
        self.folder_path = folder_path.strip("/")
        self.page_size = min(max(page_size, 1), 999)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {required_env(self.token_env)}"}

    def fetch(self) -> list[SourceDocument]:
        if self.folder_path:
            folder = quote(self.folder_path, safe="/")
            next_url = (
                f"{self.api_root}/sites/{quote(self.site_id, safe='')}/drives/"
                f"{quote(self.drive_id, safe='')}/root:/{folder}:/children"
                f"?$top={self.page_size}"
            )
        else:
            next_url = (
                f"{self.api_root}/sites/{quote(self.site_id, safe='')}/drives/"
                f"{quote(self.drive_id, safe='')}/root/children?$top={self.page_size}"
            )
        documents: list[SourceDocument] = []
        while next_url:
            payload = request_json(next_url, headers=self.headers)
            for item in payload.get("value", []):
                if not isinstance(item, dict) or "file" not in item:
                    continue
                download_url = item.get("@microsoft.graph.downloadUrl")
                if not download_url:
                    continue
                content, _ = request_bytes(download_url)
                item_id = str(item.get("id", item.get("name", "")))
                documents.append(
                    SourceDocument(
                        source_id=item_id,
                        uri=str(
                            item.get(
                                "webUrl",
                                f"{self.api_root}/sites/{self.site_id}/drives/{self.drive_id}/items/{item_id}",
                            )
                        ),
                        title=str(item.get("name", item_id)),
                        content=content.decode("utf-8", errors="replace"),
                        modified_at=item.get("lastModifiedDateTime"),
                        metadata={
                            "size_bytes": item.get("size"),
                            "mime_type": item["file"].get("mimeType"),
                        },
                    )
                )
            next_url = payload.get("@odata.nextLink")
        return documents

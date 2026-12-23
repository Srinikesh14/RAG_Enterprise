"""Source connector interfaces and local implementations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


class ConnectorError(RuntimeError):
    pass


class BaseConnector(ABC):
    @abstractmethod
    def fetch(self, source: str | Path, **kwargs: Any) -> bytes:
        """Fetch raw bytes for a source."""

    def read(self, source: str | Path, **kwargs: Any) -> bytes:
        return self.fetch(source, **kwargs)

    def ingest(self, source: str | Path, **kwargs: Any) -> bytes:
        return self.fetch(source, **kwargs)


class Connector(BaseConnector):
    """A concrete no-op base for duck-typed connectors."""

    def fetch(self, source: str | Path, **kwargs: Any) -> bytes:
        raise NotImplementedError


class LocalFileConnector(BaseConnector):
    def fetch(self, source: str | Path, **kwargs: Any) -> bytes:
        path = Path(source)
        if not path.is_file():
            raise ConnectorError(f"Local file not found: {path}")
        try:
            return path.read_bytes()
        except OSError as exc:
            raise ConnectorError(str(exc)) from exc


class WebConnector(BaseConnector):
    def __init__(self, timeout_seconds: float = 20.0) -> None:
        self.timeout_seconds = timeout_seconds

    def fetch(self, source: str | Path, **kwargs: Any) -> bytes:
        url = str(source)
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ConnectorError("Web connector requires an HTTP(S) URL")
        timeout = kwargs.pop("timeout", self.timeout_seconds)
        try:
            import urllib.request

            request = urllib.request.Request(url, headers={"User-Agent": "Enterprise-RAG/1.0"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except Exception as exc:
            raise ConnectorError(f"Unable to fetch {url}: {exc}") from exc

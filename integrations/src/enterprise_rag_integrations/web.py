"""Single-page URL connector using only the Python standard library."""

from __future__ import annotations

import ipaddress
import socket
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from enterprise_rag_integrations.base import Connector, SourceDocument


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._hidden_depth += 1
        elif tag in {"p", "div", "br", "li", "h1", "h2", "h3"} and not self._hidden_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._hidden_depth:
            self._hidden_depth -= 1
        elif tag in {"p", "div", "li"} and not self._hidden_depth:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth and data.strip():
            self.parts.append(data.strip())


def html_to_text(value: str) -> str:
    parser = _TextExtractor()
    parser.feed(value)
    return " ".join(" ".join(parser.parts).split())


class UrlConnector(Connector):
    """Fetch one public or explicitly configured HTTP(S) page as readable text."""

    name = "url"

    def __init__(self, url: str, *, timeout: float = 10, max_bytes: int = 2_000_000) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("URL connector only accepts absolute HTTP or HTTPS URLs")
        if parsed.username or parsed.password:
            raise ValueError("URL credentials are not allowed")
        self._validate_public_destination(
            parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
        )
        self.url = url
        self.timeout = timeout
        self.max_bytes = max_bytes

    @staticmethod
    def _validate_public_destination(hostname: str | None, port: int) -> None:
        if not hostname:
            raise ValueError("URL must include a hostname")
        try:
            addresses = {item[4][0] for item in socket.getaddrinfo(hostname, port)}
        except (socket.gaierror, ValueError) as exc:
            raise ValueError("URL hostname could not be resolved") from exc
        if not addresses:
            raise ValueError("URL hostname did not resolve")
        for address in addresses:
            if not ipaddress.ip_address(address).is_global:
                raise ValueError("Private and non-public network destinations are blocked")

    def fetch(self) -> list[SourceDocument]:
        request = Request(self.url, headers={"User-Agent": "EnterpriseRAG-Connector/1.0"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = response.read(self.max_bytes + 1)
                content_type = response.headers.get_content_type()
                final_url = response.geturl()
        except (HTTPError, URLError) as exc:
            raise RuntimeError(f"Unable to fetch {self.url}: {exc}") from exc
        final = urlparse(final_url)
        self._validate_public_destination(
            final.hostname,
            final.port or (443 if final.scheme == "https" else 80),
        )
        if len(body) > self.max_bytes:
            raise ValueError(f"Response from {self.url} exceeds {self.max_bytes} bytes")
        text = body.decode("utf-8", errors="replace")
        if content_type == "text/html":
            text = html_to_text(text)
        return [
            SourceDocument(
                source_id=self.url,
                uri=self.url,
                title=self.url,
                content=text,
                metadata={"content_type": content_type},
            )
        ]

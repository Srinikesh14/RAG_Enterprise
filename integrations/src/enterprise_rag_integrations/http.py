"""Small standard-library HTTP helpers shared by API-backed connectors."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15,
    max_bytes: int = 10_000_000,
) -> tuple[bytes, str]:
    request = Request(url, headers=headers or {})
    try:
        with urlopen(request, timeout=timeout) as response:
            data = response.read(max_bytes + 1)
            content_type = response.headers.get("Content-Type", "")
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"HTTP request failed for {url}: {exc}") from exc
    if len(data) > max_bytes:
        raise ValueError(f"Response from {url} exceeds {max_bytes} bytes")
    return data, content_type


def request_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15,
) -> dict[str, Any]:
    data, _ = request_bytes(url, headers=headers, timeout=timeout)
    try:
        result = json.loads(data.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Expected a JSON response from {url}") from exc
    if not isinstance(result, dict):
        raise ValueError(f"Expected a JSON object from {url}")
    return result

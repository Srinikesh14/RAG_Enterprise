"""File validation and hashing utilities."""

from __future__ import annotations

import hashlib
import ipaddress
import mimetypes
import socket
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: str
    valid: bool
    sha256: str | None = None
    size_bytes: int | None = None
    mime_type: str | None = None
    errors: list[str] = Field(default_factory=list)


def compute_sha256(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def detect_mime_type(path: str | Path) -> str:
    mime_type, _ = mimetypes.guess_type(str(path))
    return mime_type or "application/octet-stream"


def validate_file(
    path: str | Path,
    *,
    allowed_extensions: Iterable[str] | None = None,
    max_size_bytes: int | None = None,
) -> ValidationResult:
    file_path = Path(path)
    errors: list[str] = []
    if not file_path.exists():
        errors.append("File does not exist")
    elif not file_path.is_file():
        errors.append("Path is not a regular file")

    if not errors:
        suffix = file_path.suffix.lower()
        if allowed_extensions:
            allowed = {
                item.lower() if item.startswith(".") else f".{item.lower()}"
                for item in allowed_extensions
            }
            if suffix not in allowed:
                errors.append(f"Unsupported file extension: {suffix or '(none)'}")
        size = file_path.stat().st_size
        if max_size_bytes is not None and size > max_size_bytes:
            errors.append("File exceeds maximum size")
    else:
        size = None

    sha256 = compute_sha256(file_path) if not errors else None
    return ValidationResult(
        path=str(file_path),
        valid=not errors,
        sha256=sha256,
        size_bytes=size,
        mime_type=detect_mime_type(file_path) if file_path.exists() else None,
        errors=errors,
    )


def validate_public_http_url(url: str) -> str:
    """Reject unsupported and private-network HTTP(S) destinations."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Only HTTP and HTTPS URLs are allowed")
    if not parsed.hostname:
        raise ValueError("URL must include a hostname")
    if parsed.username or parsed.password:
        raise ValueError("URL credentials are not allowed")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, port)}
    except (socket.gaierror, ValueError) as exc:
        raise ValueError("URL hostname could not be resolved") from exc
    if not addresses:
        raise ValueError("URL hostname did not resolve")
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            raise ValueError(
                "Private, loopback, link-local, multicast, reserved and unspecified addresses are blocked"
            )
    return url

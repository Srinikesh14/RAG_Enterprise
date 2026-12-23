"""Connector factory for worker configuration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, urlparse

from enterprise_rag_integrations.base import Connector
from enterprise_rag_integrations.confluence import ConfluenceConnector
from enterprise_rag_integrations.filesystem import LocalFilesystemConnector
from enterprise_rag_integrations.google_drive import GoogleDriveConnector
from enterprise_rag_integrations.mongodb import MongoDBConnector
from enterprise_rag_integrations.postgres import PostgreSQLConnector
from enterprise_rag_integrations.rest import RestApiConnector
from enterprise_rag_integrations.s3 import S3Connector
from enterprise_rag_integrations.sharepoint import SharePointConnector
from enterprise_rag_integrations.web import UrlConnector

CONNECTOR_TYPES: dict[str, type[Connector]] = {
    connector.name: connector
    for connector in (
        LocalFilesystemConnector,
        UrlConnector,
        S3Connector,
        PostgreSQLConnector,
        MongoDBConnector,
        RestApiConnector,
        GoogleDriveConnector,
        SharePointConnector,
        ConfluenceConnector,
    )
}

_INLINE_SECRET_KEYS = {
    "access_key",
    "access_token",
    "api_key",
    "authorization",
    "auth",
    "client_secret",
    "connection_string",
    "connection_uri",
    "credentials",
    "dsn",
    "password",
    "refresh_token",
    "secret",
    "token",
}


def validate_connector_config(connector_type: str, config: dict[str, Any]) -> None:
    """Reject inline credentials before connector settings are serialized or used."""
    if connector_type not in CONNECTOR_TYPES:
        supported = ", ".join(sorted(CONNECTOR_TYPES))
        raise ValueError(f"Unknown connector {connector_type!r}; expected one of: {supported}")
    if not isinstance(config, dict):
        raise TypeError("connector config must be a dictionary")

    def validate_values(values: Mapping[str, Any]) -> None:
        for key, value in values.items():
            normalized_key = key.lower().replace("-", "_")
            is_environment_reference = normalized_key.endswith("_env")
            if not is_environment_reference and any(
                secret_key in normalized_key for secret_key in _INLINE_SECRET_KEYS
            ):
                raise ValueError(
                    f"Connector credential {key!r} must be provided through an environment variable"
                )
            if isinstance(value, Mapping):
                validate_values(value)
            is_url_value = (
                normalized_key in {"url", "uri", "endpoint", "base_url"}
                or normalized_key.endswith("_url")
                or normalized_key.endswith("_uri")
            )
            if not is_environment_reference and is_url_value and isinstance(value, str):
                parsed = urlparse(value)
                if parsed.username or parsed.password:
                    raise ValueError("Connector URLs must not embed credentials")
                for query_key, _ in parse_qsl(parsed.query):
                    query_key = query_key.lower().replace("-", "_")
                    if any(secret_key in query_key for secret_key in _INLINE_SECRET_KEYS):
                        raise ValueError(
                            "Connector URLs must not include credential query parameters"
                        )

    validate_values(config)


def create_connector(connector_type: str, config: dict[str, Any]) -> Connector:
    """Create a connector from non-secret configuration; credentials are read from env."""
    try:
        factory = CONNECTOR_TYPES[connector_type]
    except KeyError as exc:
        supported = ", ".join(sorted(CONNECTOR_TYPES))
        raise ValueError(
            f"Unknown connector {connector_type!r}; expected one of: {supported}"
        ) from exc
    validate_connector_config(connector_type, config)
    return factory(**config)

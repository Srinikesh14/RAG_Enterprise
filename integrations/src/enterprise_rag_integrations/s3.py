"""S3-compatible object-store connector (requires the optional boto3 dependency)."""

from __future__ import annotations

import os
from typing import Any

from enterprise_rag_integrations.base import Connector, SourceDocument, required_env


class S3Connector(Connector):
    """Read text objects from an S3 bucket using boto3's environment credential chain."""

    name = "s3"

    def __init__(
        self,
        bucket: str | None = None,
        *,
        prefix: str = "",
        endpoint_env: str = "S3_ENDPOINT_URL",
        region_env: str = "AWS_DEFAULT_REGION",
        max_objects: int = 1000,
        max_content_bytes: int = 10_000_000,
    ) -> None:
        if max_objects < 0:
            raise ValueError("max_objects must not be negative")
        self.bucket = bucket or required_env("S3_BUCKET")
        self.prefix = prefix
        self.endpoint_env = endpoint_env
        self.region_env = region_env
        self.max_objects = max_objects
        self.max_content_bytes = max_content_bytes

    def fetch(self) -> list[SourceDocument]:
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("S3 connector requires the optional 'boto3' dependency") from exc

        client_options: dict[str, Any] = {}
        endpoint = os.getenv(self.endpoint_env)
        region = os.getenv(self.region_env)
        if endpoint:
            client_options["endpoint_url"] = endpoint
        if region:
            client_options["region_name"] = region
        client_options["aws_access_key_id"] = required_env("AWS_ACCESS_KEY_ID")
        client_options["aws_secret_access_key"] = required_env("AWS_SECRET_ACCESS_KEY")
        session_token = os.getenv("AWS_SESSION_TOKEN")
        if session_token:
            client_options["aws_session_token"] = session_token
        client = boto3.client("s3", **client_options)
        documents: list[SourceDocument] = []
        if self.max_objects == 0:
            return documents
        continuation_token: str | None = None
        while len(documents) < self.max_objects:
            options: dict[str, Any] = {
                "Bucket": self.bucket,
                "Prefix": self.prefix,
                "MaxKeys": min(self.max_objects - len(documents), 1000),
            }
            if continuation_token:
                options["ContinuationToken"] = continuation_token
            response = client.list_objects_v2(**options)
            for item in response.get("Contents", []):
                key = item["Key"]
                if key.endswith("/"):
                    continue
                payload = client.get_object(Bucket=self.bucket, Key=key)
                body = payload["Body"].read(self.max_content_bytes + 1)
                if len(body) > self.max_content_bytes:
                    raise ValueError(f"S3 object {key!r} exceeds {self.max_content_bytes} bytes")
                documents.append(
                    SourceDocument(
                        source_id=key,
                        uri=f"s3://{self.bucket}/{key}",
                        title=key.rsplit("/", 1)[-1],
                        content=body.decode("utf-8", errors="replace"),
                        modified_at=item.get("LastModified").isoformat()
                        if item.get("LastModified")
                        else None,
                        metadata={"size_bytes": item.get("Size"), "etag": item.get("ETag")},
                    )
                )
                if len(documents) == self.max_objects:
                    break
            continuation_token = response.get("NextContinuationToken")
            if not continuation_token:
                break
        return documents

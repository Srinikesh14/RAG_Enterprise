"""Environment-backed application settings."""

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = Field(
        default="sqlite:///./enterprise_rag.db",
        validation_alias=AliasChoices("RAG_DATABASE_URL", "DATABASE_URL"),
    )
    auto_create_schema: bool | None = Field(
        default=None,
        validation_alias=AliasChoices("RAG_AUTO_CREATE_SCHEMA", "AUTO_CREATE_SCHEMA"),
    )
    storage_backend: str = Field(
        default="filesystem",
        validation_alias=AliasChoices("RAG_STORAGE_BACKEND", "STORAGE_BACKEND"),
    )
    storage_path: str = Field(
        default="./data/objects",
        validation_alias=AliasChoices("RAG_STORAGE_PATH", "STORAGE_PATH"),
    )
    minio_endpoint: str = Field(
        default="localhost:9000",
        validation_alias=AliasChoices("RAG_MINIO_ENDPOINT", "MINIO_ENDPOINT"),
    )
    minio_access_key: str = Field(
        default="minioadmin",
        validation_alias=AliasChoices(
            "RAG_MINIO_ACCESS_KEY", "MINIO_ACCESS_KEY", "MINIO_ROOT_USER"
        ),
    )
    minio_secret_key: str = Field(
        default="minioadmin",
        validation_alias=AliasChoices(
            "RAG_MINIO_SECRET_KEY", "MINIO_SECRET_KEY", "MINIO_ROOT_PASSWORD"
        ),
    )
    minio_bucket: str = Field(
        default="enterprise-rag",
        validation_alias=AliasChoices("RAG_MINIO_BUCKET", "MINIO_BUCKET"),
    )
    minio_secure: bool = Field(
        default=False,
        validation_alias=AliasChoices("RAG_MINIO_SECURE", "MINIO_SECURE"),
    )
    redis_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("RAG_REDIS_URL", "REDIS_URL"),
    )
    redis_queue_name: str = "enterprise_rag:ingestion"
    max_upload_bytes: int = 50 * 1024 * 1024

    model_config = SettingsConfigDict(env_prefix="RAG_", env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()

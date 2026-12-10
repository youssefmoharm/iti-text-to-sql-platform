from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "development-only-secret-change-me-123456"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_name: str = "Multi-Tenant Text-to-SQL and Document Chat"
    environment: str = "development"
    database_url: str = "sqlite:///./platform.db"
    jwt_secret: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    encryption_key: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    embedding_model: str | None = None
    embedding_base_url: str | None = None
    embedding_api_key: str | None = None
    embedding_dimension: int = 1024
    upload_directory: Path = Path("storage/uploads")
    storage_backend: str = "local"
    s3_endpoint_url: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_bucket: str = "documents"
    s3_region: str = "us-east-1"
    celery_broker_url: str = "redis://redis:6379/0"
    process_uploads_async: bool = False
    max_upload_size_mb: int = 20
    sql_max_rows: int = 200
    sql_max_result_bytes: int = 1048576
    sql_timeout_ms: int = 10000
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value):
        return [x.strip() for x in value.split(",")] if isinstance(value, str) else value

    @model_validator(mode="after")
    def require_real_secrets_outside_dev(self):
        # Tokens and stored database passwords are derived from jwt_secret when no
        # encryption_key is set, so the public default must never reach production.
        if self.environment not in {"development", "test"}:
            if self.jwt_secret == DEFAULT_JWT_SECRET or len(self.jwt_secret) < 32:
                raise ValueError("Set JWT_SECRET to a random value of at least 32 characters outside development")
        return self

@lru_cache
def get_settings() -> Settings:
    return Settings()

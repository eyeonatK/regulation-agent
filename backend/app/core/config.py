from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.models.base import EMBED_DIM


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-haiku-4-5"

    max_tokens: int = Field(default=1024, ge=1, le=8192)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)

    daily_call_limit: int = Field(default=200, ge=1)
    max_input_chars: int = Field(default=2000, ge=1)

    jwt_secret: SecretStr | None = None
    jwt_expire_minutes: int = Field(default=480, ge=1)

    @field_validator("jwt_secret", "jwt_expire_minutes", "upstage_api_key", mode="before")
    @classmethod
    def _blank_means_default(cls, value: object, info: ValidationInfo) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return cls.model_fields[info.field_name].default
        return value

    langfuse_enabled: bool = False
    langfuse_host: str = "http://localhost:3000"
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None

    upstage_api_key: SecretStr | None = None
    upstage_base_url: str = "https://api.upstage.ai/v1"
    upstage_parse_model: str = "document-parse"
    upstage_parse_ocr: str = Field(default="auto", pattern=r"^(auto|force)$")

    embed_model_dir: str = "../models/bge-m3"
    embed_dim: int = EMBED_DIM

    retrieval_threshold: float = Field(default=0.60, ge=0.0, le=1.0)
    retrieval_top_k: int = Field(default=12, ge=1, le=100)
    multi_query_n: int = Field(default=3, ge=1, le=10)
    rerank_top_n: int = Field(default=3, ge=1, le=20)

    reranker: str = Field(default="simple", pattern=r"^(simple|cross_encoder)$")
    rerank_model_dir: str = "../models/bge-reranker-v2-m3"
    rerank_candidates: int = Field(default=12, ge=1, le=100)
    rerank_max_length: int = Field(default=512, ge=64, le=8192)
    rerank_threshold: float = Field(default=0.2, ge=0.0, le=1.0)

    warm_up_models: bool = True

    database_url: str = "postgresql+psycopg://agent:agent@localhost:5432/agent"

    slack_bot_token: SecretStr | None = None
    slack_default_channel: str = "#general"

    allow_external_send: bool = False
    debug: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()


def mask(secret: str | None, keep: int = 6) -> str:
    if not secret:
        return "(없음)"
    return f"{secret[:keep]}...({len(secret)}자)"

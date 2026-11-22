import base64
import hashlib
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("taxpilot.config")

_DEV_JWT_FALLBACK = "taxpilot-dev-only-jwt-secret-do-not-use-in-prod-32bytes"
_DEV_MASTER_FALLBACK_SEED = b"taxpilot-dev-only-master-key-seed-do-not-use-in-prod"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    taxpilot_env: Literal["development", "test", "production"] = "development"
    app_name: str = "TaxPilot API"
    app_version: str = "0.1.0"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./taxpilot.db"
    vault_dir: str = "./vault"
    exports_dir: str = "./exports"

    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7

    taxpilot_master_key: str = ""

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    ml_eval_reports_dir: str = ""
    max_upload_size_mb: int = 15
    rag_corpus_dir: str = ""

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @field_validator("taxpilot_env", mode="before")
    @classmethod
    def _normalize_env(cls, v: str) -> str:
        return str(v).strip().lower()

    def model_post_init(self, __context: object) -> None:
        if not self.jwt_secret_key:
            if self.taxpilot_env == "production":
                raise ValueError("JWT_SECRET_KEY must be set in production mode.")
            logger.warning(
                "JWT_SECRET_KEY not set; using deterministic development default."
            )
            self.jwt_secret_key = _DEV_JWT_FALLBACK

        if not self.taxpilot_master_key:
            if self.taxpilot_env == "production":
                raise ValueError("TAXPILOT_MASTER_KEY must be set in production mode.")
            logger.warning(
                "TAXPILOT_MASTER_KEY not set; using deterministic development default."
            )
            raw_dev_key = hashlib.sha256(_DEV_MASTER_FALLBACK_SEED).digest()
            self.taxpilot_master_key = base64.urlsafe_b64encode(raw_dev_key).decode("ascii")
        else:
            # Validate 32-byte key on startup
            decoded = self.master_key_bytes
            if len(decoded) != 32:
                raise ValueError(
                    f"TAXPILOT_MASTER_KEY must decode to 32 bytes (AES-256), got {len(decoded)}."
                )

    @property
    def master_key_bytes(self) -> bytes:
        raw = self.taxpilot_master_key.strip()
        # Pad base64url if missing '='
        padded = raw + "=" * (-len(raw) % 4)
        try:
            decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
            if len(decoded) == 32:
                return decoded
        except Exception:
            pass
        if len(raw.encode("utf-8")) == 32:
            return raw.encode("utf-8")
        raise ValueError("TAXPILOT_MASTER_KEY must be a 32-byte base64url string.")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def vault_path(self) -> Path:
        p = Path(self.vault_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def exports_path(self) -> Path:
        p = Path(self.exports_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def eval_reports_path(self) -> Path:
        if self.ml_eval_reports_dir.strip():
            return Path(self.ml_eval_reports_dir.strip())
        return Path(__file__).resolve().parents[3] / "ml" / "eval_reports"

    @property
    def rag_corpus_path(self) -> Path:
        if self.rag_corpus_dir.strip():
            return Path(self.rag_corpus_dir.strip())
        return Path(__file__).resolve().parents[1] / "copilot" / "corpus"


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""Centralized configuration for TracePilot backend and worker."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"

    # Database
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'tracepilot.db').as_posix()}"

    # Security / JWT
    jwt_secret: str = "dev-only-change-this-to-a-long-random-secret-key-min-32-chars"
    jwt_issuer: str = "tracepilot-api"
    jwt_audience: str = "tracepilot-web"
    jwt_expire_minutes: int = 60

    # Operating mode & limits
    upload_mode: str = "private"  # "private" | "sample_only"
    max_log_bytes: int = 10 * 1024 * 1024
    max_log_rows: int = 50_000
    max_pcap_bytes: int = 25 * 1024 * 1024
    max_pcap_packets: int = 100_000
    max_active_cases_per_owner: int = 2
    job_lease_seconds: int = 15
    job_heartbeat_seconds: int = 5
    job_deadline_seconds: int = 60
    raw_retention_hours: int = 24
    case_retention_days: int = 7
    delete_purge_minutes: int = 15

    # Paths
    private_storage_dir: str = str(PROJECT_ROOT / "data" / "private_uploads")
    runbooks_dir: str = str(PROJECT_ROOT / "runbooks")
    samples_dir: str = str(PROJECT_ROOT / "samples" / "data")
    samples_manifest: str = str(PROJECT_ROOT / "samples" / "manifest.json")
    chroma_persist_dir: str = str(PROJECT_ROOT / "data" / "chroma_data")

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Hybrid AI / RAG settings
    ai_enabled: bool = False
    ai_provider: str = "auto"  # "disabled" | "ollama" | "groq" | "auto" | "compare"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    ollama_embed_model: str = "nomic-embed-text"
    ai_timeout_seconds: int = 30
    embedding_model: str = "all-MiniLM-L6-v2"
    rag_min_similarity: float = 0.25

    # Groq (strictly opt-in for synthetic samples only; never receives private uploaded logs)
    groq_enabled: bool = False
    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"

    # Public demo AI rate/quota limits (enforced when UPLOAD_MODE=sample_only)
    demo_ai_max_calls_per_guest: int = 6
    demo_ai_max_calls_global_per_day: int = 40

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def is_mysql(self) -> bool:
        return self.database_url.startswith("mysql")

    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_enabled and self.groq_api_key.strip())

    def validate_production_config(self) -> list[str]:
        """Validate critical security settings; raise ValueError in production when insecure."""
        issues: list[str] = []
        if "dev-only" in self.jwt_secret.lower() or len(self.jwt_secret) < 32:
            issues.append("JWT_SECRET must be a strong secret of at least 32 characters (not the dev default).")
        if any(o.strip() == "*" for o in self.cors_origin_list):
            issues.append("CORS_ORIGINS must not contain wildcard '*' when credentials are enabled.")
        if self.groq_enabled and not self.groq_api_key.strip():
            issues.append("GROQ_ENABLED=true requires a non-empty GROQ_API_KEY.")
        if self.app_env.lower() == "production" and issues:
            raise ValueError("Unsafe production configuration: " + " ".join(issues))
        return issues


@lru_cache
def get_settings() -> Settings:
    return Settings()

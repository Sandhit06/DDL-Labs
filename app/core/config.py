"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for PulseBI."""

    app_name: str = "PulseBI — AI Data Analyst & BI Agent"
    app_version: str = "1.0.0"
    environment: str = os.getenv("ENVIRONMENT", "development")
    database_path: Path = Path(
        os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "pulsebi.db"))
    )
    raw_data_dir: Path = Path(
        os.getenv("RAW_DATA_DIR", str(BASE_DIR / "data" / "raw"))
    )
    # LLM configuration: supports "gemini", "openai", "anthropic", or "auto" (uses available key, falls back to deterministic grounded engine)
    llm_provider: str = os.getenv("LLM_PROVIDER", "auto").lower()
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest")
    llm_timeout_seconds: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "20.0"))
    inactive_days_threshold: int = int(os.getenv("INACTIVE_DAYS_THRESHOLD", "60"))
    max_sql_rows: int = int(os.getenv("MAX_SQL_ROWS", "200"))

    @property
    def active_llm_info(self) -> dict[str, str]:
        """Return the resolved LLM provider and model currently active."""
        provider = self.llm_provider
        if provider == "gemini" or (provider == "auto" and self.gemini_api_key):
            return {
                "provider": "Google Gemini" if self.gemini_api_key else "Deterministic Grounded Fallback (Gemini key unset)",
                "model": self.gemini_model if self.gemini_api_key else "rule-grounded-v1",
                "mode": "live_llm" if self.gemini_api_key else "deterministic_fallback",
            }
        if provider == "openai" or (provider == "auto" and self.openai_api_key):
            return {
                "provider": "OpenAI" if self.openai_api_key else "Deterministic Grounded Fallback (OpenAI key unset)",
                "model": self.openai_model if self.openai_api_key else "rule-grounded-v1",
                "mode": "live_llm" if self.openai_api_key else "deterministic_fallback",
            }
        if provider == "anthropic" or (provider == "auto" and self.anthropic_api_key):
            return {
                "provider": "Anthropic" if self.anthropic_api_key else "Deterministic Grounded Fallback (Anthropic key unset)",
                "model": self.anthropic_model if self.anthropic_api_key else "rule-grounded-v1",
                "mode": "live_llm" if self.anthropic_api_key else "deterministic_fallback",
            }
        return {
            "provider": "Deterministic Grounded Fallback (set GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY for live LLM)",
            "model": "rule-grounded-v1",
            "mode": "deterministic_fallback",
        }


settings = Settings()

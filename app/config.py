"""
Configuration management for the Agentic Backend application.
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )
    
    # LLM Configuration
    openai_api_key: str = ""
    openai_base_url: str | None = None  # For third-party OpenAI-compatible services
    openai_model: str = "gpt-5.2"
    
    
    # PostgreSQL Configuration
    database_url: str = "postgresql+asyncpg://user:password@localhost:5432/agentic_backend"
    
    # Application Settings
    app_env: Literal["development", "production", "testing"] = "development"
    debug: bool = True
    secret_key: str = "change-me-in-production"
    host: str = "0.0.0.0"
    port: int = 8000
    
    # File Storage
    generated_files_dir: Path = Path("./generated_files")
    
    # Memory Settings
    max_conversation_turns: int = 10
    summary_threshold: int = 8
    long_term_memory_top_k: int = 5
    
    # Session Settings
    session_ttl_seconds: int = 7200  # 2 hours
    max_sessions_per_user: int = 10
    
    @property
    def is_debug(self) -> bool:
        return self.debug and self.app_env == "development"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings = get_settings()

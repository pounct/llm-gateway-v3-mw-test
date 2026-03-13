"""
Phoenix LLM Gateway - Configuration
Version: 1.1.0

Centralized configuration management.
"""

import os
from typing import List, Optional
from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # =========================================================================
    # SERVER
    # =========================================================================
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = False
    
    # =========================================================================
    # DATABASE
    # =========================================================================
    DATABASE_URL: str = "sqlite+aiosqlite:///./phoenix/runtime/phoenix.db"
    
    # =========================================================================
    # PROVIDERS
    # =========================================================================
    OPENAI_API_KEY: Optional[str] = None
    OLLAMAFREE_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None
    
    # =========================================================================
    # SECURITY
    # =========================================================================
    JWT_SECRET: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_HOURS: int = 24
    API_KEY_SALT: str = "change-me-too"
    
    # =========================================================================
    # TIMEOUTS
    # =========================================================================
    GLOBAL_TIMEOUT_SECONDS: int = 60
    PROVIDER_TIMEOUT_SECONDS: int = 20
    
    # =========================================================================
    # FALLBACK
    # =========================================================================
    FALLBACK_PROVIDERS: str = "ollama_free,ollama,openai"
    
    @property
    def fallback_providers_list(self) -> List[str]:
        return [p.strip() for p in self.FALLBACK_PROVIDERS.split(",")]
    
    # =========================================================================
    # BUDGET
    # =========================================================================
    BUDGET_ESTIMATION_BUFFER: float = 1.2
    
    # =========================================================================
    # CACHE
    # =========================================================================
    CACHE_TTL_HOURS: int = 24
    CACHE_MAX_ENTRIES: int = 1000
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    
    # =========================================================================
    # HEALTH CHECK
    # =========================================================================
    MODEL_REFRESH_INTERVAL_MINUTES: int = 10
    MAX_FAILURES_BEFORE_UNAVAILABLE: int = 3
    HEALTH_CHECK_TIMEOUT_SECONDS: int = 5
    
    # =========================================================================
    # LOGGING
    # =========================================================================
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True


# Global settings instance
settings = Settings()


# =============================================================================
# CONFIGURATION CLASSES
# =============================================================================

class GatewayConfig:
    """Runtime configuration derived from settings."""
    
    # Timeout settings
    GLOBAL_TIMEOUT_SECONDS: int = Field(default_factory=lambda: settings.GLOBAL_TIMEOUT_SECONDS)
    PROVIDER_TIMEOUT_SECONDS: int = Field(default_factory=lambda: settings.PROVIDER_TIMEOUT_SECONDS)
    
    # Fallback providers
    FALLBACK_PROVIDERS: List[str] = Field(default_factory=lambda: settings.fallback_providers_list)
    
    # Budget estimation
    BUDGET_ESTIMATION_BUFFER: float = Field(default_factory=lambda: settings.BUDGET_ESTIMATION_BUFFER)
    
    # Cache settings
    CACHE_TTL_HOURS: int = Field(default_factory=lambda: settings.CACHE_TTL_HOURS)
    CACHE_MAX_ENTRIES: int = Field(default_factory=lambda: settings.CACHE_MAX_ENTRIES)


def get_settings() -> Settings:
    """Get the global settings instance."""
    return settings


def reload_settings() -> Settings:
    """Reload settings from environment."""
    global settings
    settings = Settings()
    return settings

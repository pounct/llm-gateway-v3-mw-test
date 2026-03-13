"""
Phoenix LLM Gateway - Database Models
Version: 1.1.0

SQLAlchemy models for tenants, usage logs, and API keys.
"""

import uuid
from datetime import datetime
from typing import Optional, List
from sqlalchemy import Column, String, Float, Integer, Boolean, DateTime, JSON, ForeignKey, Text
from sqlalchemy.orm import relationship, DeclarativeBase
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    """Base class for all models."""
    pass


class Tenant(Base):
    """
    Tenant model - represents an API user/account.
    
    Each tenant has:
    - API key for authentication
    - Budget limit and current spend
    - Allowed models (optional restriction)
    - Usage logs
    """
    __tablename__ = "tenants"
    
    # Primary key
    api_key = Column(String(64), primary_key=True, index=True)
    
    # Identity
    user_id = Column(String(64), nullable=True, index=True)
    name = Column(String(128), nullable=False)
    email = Column(String(255), nullable=True, unique=True)
    
    # Budget
    budget_limit = Column(Float, default=0.0)
    current_spend = Column(Float, default=0.0)
    billing_cycle_start = Column(DateTime, default=func.now())
    
    # Access control
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)
    allowed_models = Column(JSON, nullable=True)  # List of allowed models, None = all
    allowed_providers = Column(JSON, nullable=True)  # List of allowed providers
    
    # Rate limits
    rate_limit_per_minute = Column(Integer, default=60)
    rate_limit_per_day = Column(Integer, default=10000)
    
    # Timestamps
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    usage_logs = relationship("UsageLog", back_populates="tenant", lazy="dynamic")
    api_keys = relationship("APIKey", back_populates="tenant", lazy="dynamic")
    
    @property
    def remaining_budget(self) -> float:
        """Get remaining budget."""
        return max(0, self.budget_limit - self.current_spend)
    
    @property
    def budget_usage_percent(self) -> float:
        """Get budget usage percentage."""
        if self.budget_limit <= 0:
            return 0.0
        return min(100, (self.current_spend / self.budget_limit) * 100)
    
    def is_model_allowed(self, model: str) -> bool:
        """Check if a model is allowed for this tenant."""
        if not self.allowed_models:
            return True
        return model in self.allowed_models
    
    def is_provider_allowed(self, provider: str) -> bool:
        """Check if a provider is allowed for this tenant."""
        if not self.allowed_providers:
            return True
        return provider in self.allowed_providers


class UsageLog(Base):
    """
    Usage log model - tracks each API call.
    
    Records:
    - Tokens used
    - Cost
    - Model/provider used
    - Request metadata
    """
    __tablename__ = "usage_logs"
    
    # Primary key
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    
    # Foreign key
    tenant_api_key = Column(String(64), ForeignKey("tenants.api_key"), nullable=False, index=True)
    
    # Request info
    request_id = Column(String(32), nullable=True, index=True)
    endpoint = Column(String(64), nullable=True)
    method = Column(String(8), nullable=True)
    
    # Model info
    provider = Column(String(32), nullable=True, index=True)
    model = Column(String(64), nullable=False, index=True)
    
    # Usage
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    
    # Cost
    cost = Column(Float, default=0.0)
    
    # Performance
    latency_ms = Column(Float, nullable=True)
    
    # Cache
    cached = Column(Boolean, default=False)
    
    # Status
    success = Column(Boolean, default=True)
    error_code = Column(String(32), nullable=True)
    error_message = Column(Text, nullable=True)
    
    # Timestamp
    created_at = Column(DateTime, default=func.now(), index=True)
    
    # Relationships
    tenant = relationship("Tenant", back_populates="usage_logs")
    
    @property
    def tokens_per_second(self) -> Optional[float]:
        """Calculate tokens per second."""
        if self.latency_ms and self.latency_ms > 0:
            return self.total_tokens / (self.latency_ms / 1000)
        return None


class APIKey(Base):
    """
    Additional API keys for a tenant.
    
    Allows multiple API keys per tenant.
    """
    __tablename__ = "api_keys"
    
    # Primary key
    key = Column(String(64), primary_key=True, index=True)
    
    # Foreign key
    tenant_api_key = Column(String(64), ForeignKey("tenants.api_key"), nullable=False)
    
    # Metadata
    name = Column(String(64), nullable=True)  # e.g., "Production", "Development"
    is_active = Column(Boolean, default=True)
    
    # Timestamps
    created_at = Column(DateTime, default=func.now())
    last_used_at = Column(DateTime, nullable=True)
    
    # Relationships
    tenant = relationship("Tenant", back_populates="api_keys")


# =============================================================================
# PYDANTIC SCHEMAS FOR API
# =============================================================================

from pydantic import BaseModel, Field
from typing import Any
from datetime import datetime as dt


class TenantCreate(BaseModel):
    """Schema for creating a tenant."""
    name: str = Field(..., min_length=1, max_length=128)
    email: Optional[str] = None
    budget_limit: float = Field(default=0.0, ge=0)
    allowed_models: Optional[List[str]] = None
    allowed_providers: Optional[List[str]] = None


class TenantResponse(BaseModel):
    """Schema for tenant response."""
    api_key: str
    name: str
    email: Optional[str]
    budget_limit: float
    current_spend: float
    remaining_budget: float
    budget_usage_percent: float
    is_active: bool
    allowed_models: Optional[List[str]]
    allowed_providers: Optional[List[str]]
    created_at: dt
    
    class Config:
        from_attributes = True


class UsageLogResponse(BaseModel):
    """Schema for usage log response."""
    id: str
    request_id: Optional[str]
    provider: Optional[str]
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost: float
    latency_ms: Optional[float]
    cached: bool
    success: bool
    created_at: dt
    
    class Config:
        from_attributes = True


class UsageSummary(BaseModel):
    """Schema for usage summary."""
    user: str
    budget_limit: float
    current_spend: float
    remaining_budget: float
    budget_usage_percent: float
    total_requests: int
    total_tokens: int
    usage_by_model: dict
    usage_by_provider: dict

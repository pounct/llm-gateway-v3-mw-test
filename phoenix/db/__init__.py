"""
Phoenix LLM Gateway - Database Module
Version: 1.1.0
"""

from .database import (
    engine,
    AsyncSessionLocal,
    init_db,
    get_db,
    get_db_session
)

from .models import (
    Base,
    Tenant,
    UsageLog,
    APIKey,
    TenantCreate,
    TenantResponse,
    UsageLogResponse,
    UsageSummary
)

from .crud import (
    get_tenant_by_key,
    get_tenant_by_email,
    create_tenant,
    update_tenant_budget,
    increment_spend_atomic,
    reset_tenant_spend,
    deactivate_tenant,
    log_usage,
    get_usage_logs,
    get_usage_summary,
    create_api_key,
    revoke_api_key
)

__all__ = [
    # Database
    "engine",
    "AsyncSessionLocal",
    "init_db",
    "get_db",
    "get_db_session",
    
    # Models
    "Base",
    "Tenant",
    "UsageLog",
    "APIKey",
    "TenantCreate",
    "TenantResponse",
    "UsageLogResponse",
    "UsageSummary",
    
    # CRUD
    "get_tenant_by_key",
    "get_tenant_by_email",
    "create_tenant",
    "update_tenant_budget",
    "increment_spend_atomic",
    "reset_tenant_spend",
    "deactivate_tenant",
    "log_usage",
    "get_usage_logs",
    "get_usage_summary",
    "create_api_key",
    "revoke_api_key"
]

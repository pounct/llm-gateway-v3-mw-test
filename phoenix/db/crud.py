"""
Phoenix LLM Gateway - CRUD Operations
Version: 1.1.0

Database CRUD operations for tenants and usage logs.
"""

from typing import Optional, List
from datetime import datetime, timedelta
from sqlalchemy import select, update, func
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Tenant, UsageLog, APIKey


# =============================================================================
# TENANT OPERATIONS
# =============================================================================

async def get_tenant_by_key(db: AsyncSession, api_key: str) -> Optional[Tenant]:
    """
    Get tenant by API key.
    
    Args:
        db: Database session
        api_key: API key to look up
        
    Returns:
        Tenant or None
    """
    result = await db.execute(
        select(Tenant).where(Tenant.api_key == api_key)
    )
    return result.scalars().first()


async def get_tenant_by_email(db: AsyncSession, email: str) -> Optional[Tenant]:
    """Get tenant by email."""
    result = await db.execute(
        select(Tenant).where(Tenant.email == email)
    )
    return result.scalars().first()


async def create_tenant(
    db: AsyncSession,
    api_key: str,
    name: str,
    email: str = None,
    budget_limit: float = 0.0,
    allowed_models: List[str] = None,
    allowed_providers: List[str] = None
) -> Tenant:
    """
    Create a new tenant.
    
    Args:
        db: Database session
        api_key: Unique API key
        name: Tenant name
        email: Optional email
        budget_limit: Budget limit in USD
        allowed_models: List of allowed models (None = all)
        allowed_providers: List of allowed providers (None = all)
        
    Returns:
        Created Tenant
    """
    tenant = Tenant(
        api_key=api_key,
        name=name,
        email=email,
        budget_limit=budget_limit,
        allowed_models=allowed_models,
        allowed_providers=allowed_providers
    )
    
    db.add(tenant)
    await db.commit()
    await db.refresh(tenant)
    
    return tenant


async def update_tenant_budget(
    db: AsyncSession,
    api_key: str,
    budget_limit: float
) -> Optional[Tenant]:
    """Update tenant budget limit."""
    await db.execute(
        update(Tenant)
        .where(Tenant.api_key == api_key)
        .values(budget_limit=budget_limit)
    )
    await db.commit()
    
    return await get_tenant_by_key(db, api_key)


async def increment_spend_atomic(
    db: AsyncSession,
    api_key: str,
    amount: float
) -> bool:
    """
    Atomically increment tenant spend.
    
    Thread-safe operation using SQL UPDATE.
    
    Args:
        db: Database session
        api_key: API key
        amount: Amount to add to spend
        
    Returns:
        True if successful
    """
    await db.execute(
        update(Tenant)
        .where(Tenant.api_key == api_key)
        .values(current_spend=Tenant.current_spend + amount)
    )
    await db.commit()
    
    return True


async def reset_tenant_spend(db: AsyncSession, api_key: str) -> Optional[Tenant]:
    """Reset tenant spend to zero (e.g., new billing cycle)."""
    await db.execute(
        update(Tenant)
        .where(Tenant.api_key == api_key)
        .values(
            current_spend=0.0,
            billing_cycle_start=datetime.utcnow()
        )
    )
    await db.commit()
    
    return await get_tenant_by_key(db, api_key)


async def deactivate_tenant(db: AsyncSession, api_key: str) -> bool:
    """Deactivate a tenant."""
    result = await db.execute(
        update(Tenant)
        .where(Tenant.api_key == api_key)
        .values(is_active=False)
    )
    await db.commit()
    
    return result.rowcount > 0


# =============================================================================
# USAGE LOG OPERATIONS
# =============================================================================

async def log_usage(
    db: AsyncSession,
    tenant: Tenant,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cost: float,
    provider: str = None,
    latency_ms: float = None,
    cached: bool = False,
    success: bool = True,
    error_code: str = None,
    error_message: str = None
) -> UsageLog:
    """
    Log API usage.
    
    Args:
        db: Database session
        tenant: Tenant object
        model: Model used
        input_tokens: Input token count
        output_tokens: Output token count
        cost: Cost in USD
        provider: Provider name
        latency_ms: Request latency
        cached: Whether response was cached
        success: Whether request succeeded
        error_code: Error code if failed
        error_message: Error message if failed
        
    Returns:
        Created UsageLog
    """
    log = UsageLog(
        tenant_api_key=tenant.api_key,
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        cost=cost,
        latency_ms=latency_ms,
        cached=cached,
        success=success,
        error_code=error_code,
        error_message=error_message
    )
    
    db.add(log)
    await db.commit()
    
    return log


async def get_usage_logs(
    db: AsyncSession,
    api_key: str,
    start_date: datetime = None,
    end_date: datetime = None,
    limit: int = 100
) -> List[UsageLog]:
    """
    Get usage logs for a tenant.
    
    Args:
        db: Database session
        api_key: API key
        start_date: Start date filter
        end_date: End date filter
        limit: Maximum results
        
    Returns:
        List of UsageLog
    """
    query = select(UsageLog).where(UsageLog.tenant_api_key == api_key)
    
    if start_date:
        query = query.where(UsageLog.created_at >= start_date)
    
    if end_date:
        query = query.where(UsageLog.created_at <= end_date)
    
    query = query.order_by(UsageLog.created_at.desc()).limit(limit)
    
    result = await db.execute(query)
    return result.scalars().all()


async def get_usage_summary(
    db: AsyncSession,
    api_key: str,
    start_date: datetime = None,
    end_date: datetime = None
) -> dict:
    """
    Get usage summary for a tenant.
    
    Returns aggregated usage statistics.
    """
    if not start_date:
        start_date = datetime.utcnow() - timedelta(days=30)
    
    if not end_date:
        end_date = datetime.utcnow()
    
    # Get tenant
    tenant = await get_tenant_by_key(db, api_key)
    if not tenant:
        return None
    
    # Get logs
    logs = await get_usage_logs(db, api_key, start_date, end_date, limit=10000)
    
    # Aggregate
    usage_by_model = {}
    usage_by_provider = {}
    total_tokens = 0
    total_requests = len(logs)
    
    for log in logs:
        # By model
        if log.model not in usage_by_model:
            usage_by_model[log.model] = {
                "requests": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cost": 0.0
            }
        usage_by_model[log.model]["requests"] += 1
        usage_by_model[log.model]["input_tokens"] += log.input_tokens
        usage_by_model[log.model]["output_tokens"] += log.output_tokens
        usage_by_model[log.model]["cost"] += log.cost
        
        # By provider
        if log.provider:
            if log.provider not in usage_by_provider:
                usage_by_provider[log.provider] = {
                    "requests": 0,
                    "tokens": 0,
                    "cost": 0.0
                }
            usage_by_provider[log.provider]["requests"] += 1
            usage_by_provider[log.provider]["tokens"] += log.total_tokens
            usage_by_provider[log.provider]["cost"] += log.cost
        
        total_tokens += log.total_tokens
    
    return {
        "user": tenant.name,
        "budget_limit": tenant.budget_limit,
        "current_spend": tenant.current_spend,
        "remaining_budget": tenant.budget_limit - tenant.current_spend,
        "budget_usage_percent": (tenant.current_spend / tenant.budget_limit * 100) if tenant.budget_limit > 0 else 0,
        "total_requests": total_requests,
        "total_tokens": total_tokens,
        "usage_by_model": usage_by_model,
        "usage_by_provider": usage_by_provider
    }


# =============================================================================
# API KEY OPERATIONS
# =============================================================================

async def create_api_key(
    db: AsyncSession,
    tenant_api_key: str,
    key: str,
    name: str = None
) -> APIKey:
    """Create an additional API key for a tenant."""
    api_key = APIKey(
        key=key,
        tenant_api_key=tenant_api_key,
        name=name
    )
    
    db.add(api_key)
    await db.commit()
    
    return api_key


async def revoke_api_key(db: AsyncSession, key: str) -> bool:
    """Revoke an API key."""
    result = await db.execute(
        update(APIKey)
        .where(APIKey.key == key)
        .values(is_active=False)
    )
    await db.commit()
    
    return result.rowcount > 0

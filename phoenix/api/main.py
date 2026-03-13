"""
Phoenix LLM Gateway - Main API Entry Point
Version: 1.1.0 (v2 - with OllamaFreeAPI)

FEATURES:
- OllamaFreeAPI as primary provider (free tier)
- Self-hosted Ollama as secondary
- OpenAI as paid fallback
- Model-Level Health Check
- Budget Pre-check
- Structured error responses
"""

import os
import time
import asyncio
from pathlib import Path
from typing import Optional, Dict, Any, List
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

# Internal imports
from .schemas import GenerateRequest, GenerateResponse
from ..llm.providers.registry import ProviderPool, set_global_pool
from ..llm.routing.smart_router import SmartRouter
from ..security.middleware import AuthMiddleware
from ..db.database import engine, Base
from ..billing.calculator import (
    calculate_cost,
    estimate_tokens,
    estimate_cost_with_buffer
)
from ..billing.pricing import get_pricing
from ..db.crud import increment_spend_atomic, log_usage
from ..errors import (
    GatewayError,
    ProviderUnavailableError,
    BudgetExceededError,
    InternalError
)


# =============================================================================
# CONFIGURATION
# =============================================================================

class GatewayConfig:
    """Centralized gateway configuration."""
    
    # Timeout settings
    GLOBAL_TIMEOUT_SECONDS: int = 60
    PROVIDER_TIMEOUT_SECONDS: int = 20
    
    # Fallback providers in priority order
    FALLBACK_PROVIDERS: List[str] = ["ollama_free", "ollama", "openai"]
    
    # Budget estimation
    BUDGET_ESTIMATION_BUFFER: float = 1.2
    
    # Cache settings
    CACHE_TTL_HOURS: int = 24


# =============================================================================
# GLOBAL STATE
# =============================================================================

provider_pool: Optional[ProviderPool] = None
router: Optional[SmartRouter] = None


# =============================================================================
# LIFESPAN
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Modern lifespan handler."""
    global provider_pool, router
    
    print("🚀 Phoenix LLM Gateway v2 starting...")
    
    # === STARTUP ===
    
    # 1. Database tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("✅ Database initialized")
    
    # 2. Load server data (for self-hosted Ollama)
    base_dir = Path(__file__).resolve().parents[2]
    data_path = base_dir / "phoenix" / "data"
    
    servers_data = []
    if data_path.exists():
        from ..llm.data.loader import load_all_servers
        servers_data = load_all_servers(str(data_path))
        print(f"✅ Loaded {len(servers_data)} self-hosted servers")
    
    # 3. Initialize provider pool
    provider_pool = ProviderPool(config=GatewayConfig)
    await provider_pool.initialize(servers_data)
    set_global_pool(provider_pool)
    print("✅ Provider pool ready")
    
    # 4. Initialize router
    router = SmartRouter(budget_limit=5.0)
    model_tracker = provider_pool.get_model_tracker()
    if model_tracker:
        router.set_model_tracker(model_tracker)
    print("✅ Smart router ready")
    
    # 5. Show available models
    models = await provider_pool.get_all_available_models()
    print("📋 Available models:")
    for prov, model_list in models.items():
        print(f"   {prov}: {len(model_list)} models")
    
    print("🟢 Phoenix LLM Gateway v2 ready")
    
    yield  # Application runs
    
    # === SHUTDOWN ===
    print("🛑 Shutting down...")
    await provider_pool.cleanup()
    print("✅ Cleanup complete")


# Create app
app = FastAPI(
    title="Phoenix LLM Gateway",
    description="Intelligent AI model orchestration with free tier support",
    version="1.1.0",
    lifespan=lifespan
)

# Middleware
app.add_middleware(AuthMiddleware)


# =============================================================================
# EXCEPTION HANDLERS
# =============================================================================

@app.exception_handler(GatewayError)
async def gateway_error_handler(request: Request, exc: GatewayError):
    """Handle gateway errors with structured response."""
    
    status_map = {
        "PROVIDERS_UNAVAILABLE": 503,
        "MODEL_NOT_FOUND": 404,
        "BUDGET_EXCEEDED": 402,
        "AUTHENTICATION_ERROR": 401,
        "RATE_LIMIT_EXCEEDED": 429,
        "TIMEOUT": 504,
        "INTERNAL_ERROR": 500
    }
    
    status = status_map.get(exc.error_code, 500)
    
    return JSONResponse(
        status_code=status,
        content=exc.to_dict()
    )


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

async def check_budget_pre_request(
    tenant,
    model: str,
    prompt: str
) -> float:
    """
    Pre-check budget before making any provider calls.
    
    Returns estimated cost.
    Raises BudgetExceededError if insufficient.
    """
    estimated_input, estimated_output = estimate_tokens(prompt)
    
    estimated_cost = estimate_cost_with_buffer(
        model=model,
        input_tokens=estimated_input,
        output_tokens=estimated_output,
        buffer=GatewayConfig.BUDGET_ESTIMATION_BUFFER
    )
    
    remaining_budget = tenant.budget_limit - tenant.current_spend
    
    if estimated_cost > remaining_budget:
        raise BudgetExceededError(
            estimated_cost=estimated_cost,
            remaining_budget=remaining_budget
        )
    
    return estimated_cost


# =============================================================================
# ENDPOINTS
# =============================================================================

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    if provider_pool and provider_pool.is_healthy():
        stats = provider_pool.get_stats()
        return {
            "status": "ok",
            "providers": stats.get("providers_cached", []),
            "version": "1.1.0"
        }
    return {"status": "degraded", "version": "1.1.0"}


@app.get("/v1/models")
async def list_models():
    """List all available models across providers."""
    if not provider_pool:
        return {"models": {}}
    
    models = await provider_pool.get_all_available_models()
    
    return {
        "models": models,
        "fallback_order": GatewayConfig.FALLBACK_PROVIDERS
    }


@app.post("/v1/generate", response_model=GenerateResponse)
async def generate_text(request: GenerateRequest, http_request: Request):
    """
    Main generation endpoint.
    
    Flow:
    1. Validate tenant and budget
    2. Route to best provider/model
    3. Execute with fallback chain
    4. Track usage and cost
    """
    tenant = getattr(http_request.state, 'tenant', None)
    db = getattr(http_request.state, 'db', None)
    api_key = getattr(http_request.state, 'api_key', None)
    
    request_id = f"req_{int(time.time() * 1000)}"
    start_time = time.time()
    
    try:
        # =============================================
        # STEP 1: BUDGET PRE-CHECK
        # =============================================
        if tenant:
            await check_budget_pre_request(
                tenant=tenant,
                model=request.model,
                prompt=request.prompt
            )
        
        # =============================================
        # STEP 2: ROUTING
        # =============================================
        provider_name, model_name = router.route(
            prompt=request.prompt,
            preferred_model=request.model
        )
        
        print(f"🎯 Routed to {provider_name}/{model_name}")
        
        # =============================================
        # STEP 3: EXECUTION WITH FALLBACK
        # =============================================
        result = await provider_pool.execute_with_fallback(
            prompt=request.prompt,
            model=model_name,
            excluded_providers=[],
            timeout_per_provider=GatewayConfig.PROVIDER_TIMEOUT_SECONDS
        )
        
        # =============================================
        # STEP 4: CALCULATE COST
        # =============================================
        usage = result.get("usage", {})
        input_tok = usage.get("input_tokens", 0)
        output_tok = usage.get("output_tokens", 0)
        
        real_cost = calculate_cost(model_name, input_tok, output_tok)
        
        # =============================================
        # STEP 5: PERSIST USAGE
        # =============================================
        if tenant and db and api_key:
            await increment_spend_atomic(db, api_key, real_cost)
            await log_usage(db, tenant, model_name, input_tok, output_tok, real_cost)
        
        latency_ms = (time.time() - start_time) * 1000
        
        print(f"✅ {request_id}: {provider_name}/{model_name} ${real_cost:.6f} ({latency_ms:.0f}ms)")
        
        return GenerateResponse(
            response=result.get("response"),
            latency_ms=result.get("latency_ms", latency_ms),
            cached=result.get("cached", False),
            model=model_name,
            provider=result.get("provider_used", provider_name),
            request_id=request_id
        )
        
    except BudgetExceededError:
        raise
        
    except ProviderUnavailableError:
        raise
        
    except HTTPException:
        raise
        
    except Exception as e:
        print(f"❌ Unexpected error {request_id}: {e}")
        raise InternalError(
            message=str(e),
            request_id=request_id
        )


@app.get("/v1/usage")
async def get_usage(http_request: Request):
    """Get usage statistics."""
    from sqlalchemy.future import select
    from ..db.models import UsageLog
    
    tenant = getattr(http_request.state, 'tenant', None)
    db = getattr(http_request.state, 'db', None)
    
    if not tenant or not db:
        raise HTTPException(401, "Authentication required")
    
    budget_limit = tenant.budget_limit
    current_spend = tenant.current_spend
    remaining = budget_limit - current_spend
    
    result = await db.execute(
        select(UsageLog).where(UsageLog.tenant_api_key == tenant.api_key)
    )
    logs = result.scalars().all()
    
    usage_by_model = {}
    for log in logs:
        if log.model not in usage_by_model:
            usage_by_model[log.model] = {
                "input_tokens": 0,
                "output_tokens": 0,
                "cost": 0.0
            }
        usage_by_model[log.model]["input_tokens"] += log.input_tokens
        usage_by_model[log.model]["output_tokens"] += log.output_tokens
        usage_by_model[log.model]["cost"] += log.cost
    
    return {
        "user": tenant.name,
        "budget_limit": round(budget_limit, 2),
        "current_spend": round(current_spend, 6),
        "remaining_budget": round(remaining, 6),
        "usage_by_model": usage_by_model
    }


# =============================================================================
# PROVIDER-SPECIFIC ENDPOINTS
# =============================================================================

@app.get("/v1/providers/status")
async def get_providers_status():
    """Get status of all providers."""
    if not provider_pool:
        return {"providers": []}
    
    models = await provider_pool.get_all_available_models()
    stats = provider_pool.get_stats()
    
    providers = []
    for provider_name, description in [
        ("ollama_free", "Free distributed API - 50+ models"),
        ("ollama", "Self-hosted Ollama servers"),
        ("openai", "OpenAI GPT models (paid)")
    ]:
        providers.append({
            "name": provider_name,
            "description": description,
            "models_count": len(models.get(provider_name, [])),
            "available": provider_name in stats.get("providers_cached", [])
        })
    
    return {
        "providers": providers,
        "fallback_chain": GatewayConfig.FALLBACK_PROVIDERS
    }

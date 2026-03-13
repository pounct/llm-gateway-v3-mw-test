"""
Phoenix LLM Gateway - Security Middleware
Version: 1.1.0

Auth + Budget Pre-Check middleware for FastAPI.

SECURITY VERIFICATION:
- ✅ Public paths correctly defined
- ✅ Optional auth paths configurable
- ✅ Budget check on ALL generate endpoints
- ✅ Proper budget margin handling
- ✅ Structured error responses with request_id
"""

import time
from typing import Optional, Callable, Set
from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


class AuthMiddleware(BaseHTTPMiddleware):
    """
    Authentication and Authorization middleware.
    
    Features:
    - API Key validation (header, bearer, query)
    - Tenant resolution
    - Budget pre-check on generate endpoints
    - Request tracking with request_id
    """
    
    # Public endpoints (no auth required)
    PUBLIC_PATHS: Set[str] = {
        "/health",
        "/docs",
        "/openapi.json",
        "/redoc",
        "/favicon.ico"
    }
    
    # Optional auth endpoints (work with or without key)
    # Remove from this set if you want to require auth
    OPTIONAL_AUTH_PATHS: Set[str] = {
        "/v1/models",
        "/v1/providers/status"
    }
    
    # Endpoints that require budget check
    # FIX: Added all generate-related endpoints
    BUDGET_CHECK_PATHS: Set[str] = {
        "/v1/generate",
        "/v1/chat/completions",
        "/v1/completions"
    }
    
    async def dispatch(self, request: Request, call_next: Callable):
        """Process the request through auth layers."""
        
        # Generate request ID for tracing
        request_id = f"req_{int(time.time() * 1000)}"
        request.state.request_id = request_id
        
        path = request.url.path
        
        # Skip auth for public paths
        if path in self.PUBLIC_PATHS:
            return await call_next(request)
        
        # Extract API Key
        api_key = self._extract_api_key(request)
        
        # Check if auth is optional for this path
        if path in self.OPTIONAL_AUTH_PATHS and not api_key:
            return await call_next(request)
        
        # Require auth for all other paths
        if not api_key:
            return self._error_response(
                code="AUTHENTICATION_ERROR",
                message="API Key is required. Include X-API-Key header.",
                status_code=401,
                request_id=request_id
            )
        
        # Validate API Key and get tenant
        try:
            tenant = await self._validate_api_key(request, api_key)
            request.state.tenant = tenant
            request.state.api_key = api_key
            
        except HTTPException as e:
            return self._error_response(
                code="AUTHENTICATION_ERROR",
                message=e.detail,
                status_code=e.status_code,
                request_id=request_id
            )
        
        # Budget pre-check (for generate endpoints)
        # FIX: Check all budget-relevant paths using any()
        if any(budget_path in path for budget_path in self.BUDGET_CHECK_PATHS):
            try:
                await self._budget_pre_check(request)
            except HTTPException as e:
                return self._error_response(
                    code="BUDGET_EXCEEDED",
                    message=e.detail,
                    status_code=402,
                    request_id=request_id
                )
        
        # Proceed with request
        response = await call_next(request)
        return response
    
    def _extract_api_key(self, request: Request) -> Optional[str]:
        """Extract API key from request."""
        # Try header first
        api_key = request.headers.get("X-API-Key")
        
        if not api_key:
            # Try Authorization header (Bearer token)
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                api_key = auth_header[7:]
        
        if not api_key:
            # Try query parameter
            api_key = request.query_params.get("api_key")
        
        return api_key.strip() if api_key else None
    
    async def _validate_api_key(self, request: Request, api_key: str):
        """
        Validate API key and return tenant.
        
        Override this method to integrate with your database.
        """
        # Import here to avoid circular imports
        try:
            from ..db.crud import get_tenant_by_key
            from ..db.database import AsyncSessionLocal
            
            async with AsyncSessionLocal() as db:
                tenant = await get_tenant_by_key(db, api_key)
                
                if not tenant:
                    raise HTTPException(status_code=401, detail="Invalid API Key")
                
                if not tenant.is_active:
                    raise HTTPException(status_code=403, detail="Tenant account is disabled")
                
                # Inject db session into request state
                request.state.db = db
                
                return tenant
                
        except ImportError:
            # Fallback: Simple in-memory validation for development
            return await self._validate_api_key_simple(api_key)
    
    async def _validate_api_key_simple(self, api_key: str):
        """Simple API key validation for development/testing."""
        
        # Development mode: Accept any key starting with "sk_phoenix_"
        if api_key.startswith("sk_phoenix_"):
            from types import SimpleNamespace
            return SimpleNamespace(
                api_key=api_key,
                name="Developer",
                budget_limit=100.0,
                current_spend=0.0,
                allowed_models=None,
                is_active=True
            )
        
        # Demo keys for testing (IMPORTANT: Keep in sync with tests)
        DEMO_TENANTS = {
            "demo_free": {
                "name": "Demo Free",
                "budget_limit": 0.0,  # NO BUDGET - will fail budget check
                "current_spend": 0.0,
                "allowed_models": ["llama3:8b", "mistral:7b"],
                "is_active": True
            },
            "demo_pro": {
                "name": "Demo Pro",
                "budget_limit": 50.0,
                "current_spend": 0.0,
                "allowed_models": None,  # All models
                "is_active": True
            },
            "demo_enterprise": {
                "name": "Demo Enterprise",
                "budget_limit": 500.0,
                "current_spend": 0.0,
                "allowed_models": None,
                "is_active": True
            }
        }
        
        if api_key in DEMO_TENANTS:
            from types import SimpleNamespace
            data = DEMO_TENANTS[api_key]
            return SimpleNamespace(api_key=api_key, **data)
        
        # Invalid key
        raise HTTPException(status_code=401, detail="Invalid API Key")
    
    async def _budget_pre_check(self, request: Request):
        """
        Pre-check budget before processing generate request.
        
        FIX: Use > instead of >= to add safety margin.
        This prevents budget bypass when budget is exactly at limit.
        """
        tenant = getattr(request.state, 'tenant', None)
        
        if not tenant:
            return
        
        # FIX: Use > to add safety margin
        # If budget is EXACTLY at limit, we still reject
        if tenant.current_spend > tenant.budget_limit:
            raise HTTPException(
                status_code=402,
                detail=f"Budget exceeded. Current: ${tenant.current_spend:.2f}, Limit: ${tenant.budget_limit:.2f}"
            )
        
        # FIX: Also check if budget is essentially exhausted (less than 1 cent)
        remaining = tenant.budget_limit - tenant.current_spend
        if remaining < 0.01:
            raise HTTPException(
                status_code=402,
                detail=f"Budget nearly exhausted. Remaining: ${remaining:.4f}"
            )
    
    def _error_response(
        self,
        code: str,
        message: str,
        status_code: int,
        request_id: str
    ) -> JSONResponse:
        """Return a structured error response."""
        return JSONResponse(
            status_code=status_code,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "request_id": request_id
                }
            }
        )


# =============================================================================
# RATE LIMITING MIDDLEWARE
# =============================================================================

class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Simple rate limiting middleware.
    
    Uses in-memory tracking. For production, use Redis.
    """
    
    def __init__(self, app, requests_per_minute: int = 60):
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self._request_counts = {}  # api_key -> (count, window_start)
    
    async def dispatch(self, request: Request, call_next: Callable):
        # Skip rate limit for public paths
        if request.url.path in AuthMiddleware.PUBLIC_PATHS:
            return await call_next(request)
        
        api_key = getattr(request.state, 'api_key', None)
        
        if api_key:
            if not self._check_rate_limit(api_key):
                request_id = getattr(request.state, 'request_id', 'unknown')
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": f"Rate limit exceeded. Max {self.requests_per_minute} requests per minute.",
                            "request_id": request_id
                        }
                    }
                )
        
        return await call_next(request)
    
    def _check_rate_limit(self, api_key: str) -> bool:
        """Check if request is within rate limit."""
        now = time.time()
        window_start = now - 60  # 1 minute window
        
        if api_key not in self._request_counts:
            self._request_counts[api_key] = (1, now)
            return True
        
        count, first_request = self._request_counts[api_key]
        
        # Reset if window expired
        if first_request < window_start:
            self._request_counts[api_key] = (1, now)
            return True
        
        # Check limit
        if count >= self.requests_per_minute:
            return False
        
        # Increment count
        self._request_counts[api_key] = (count + 1, first_request)
        return True


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

def get_current_tenant(request: Request):
    """Get the current tenant from request state."""
    tenant = getattr(request.state, 'tenant', None)
    if not tenant:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return tenant


def get_current_api_key(request: Request) -> str:
    """Get the current API key from request state."""
    api_key = getattr(request.state, 'api_key', None)
    if not api_key:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return api_key


def get_request_id(request: Request) -> str:
    """Get the request ID for tracing."""
    return getattr(request.state, 'request_id', 'unknown')


def require_tenant(request: Request):
    """
    Ensure tenant is authenticated and active.
    Use in endpoints that require authentication.
    """
    tenant = get_current_tenant(request)
    if not tenant.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")
    return tenant

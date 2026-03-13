"""
Phoenix LLM Gateway - Error Types
Version: 1.1.0

Structured error types for consistent error handling.
"""

from typing import Dict, Any, List, Optional


class GatewayError(Exception):
    """Base exception for gateway errors."""
    
    def __init__(
        self,
        message: str,
        error_code: str,
        details: Dict[str, Any] = None,
        request_id: str = None
    ):
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        self.request_id = request_id
        super().__init__(self.message)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict for JSON response."""
        return {
            "error": {
                "code": self.error_code,
                "message": self.message,
                "details": self.details,
                "request_id": self.request_id
            }
        }


class ProviderUnavailableError(GatewayError):
    """All providers failed."""
    
    def __init__(
        self,
        attempted_providers: List[str],
        last_error: str,
        request_id: str = None
    ):
        super().__init__(
            message="All AI providers are currently unavailable. Please try again later.",
            error_code="PROVIDERS_UNAVAILABLE",
            details={
                "attempted_providers": attempted_providers,
                "last_error": last_error
            },
            request_id=request_id
        )


class ModelNotFoundError(GatewayError):
    """Model not found on any provider."""
    
    def __init__(
        self,
        model: str,
        checked_providers: List[str],
        request_id: str = None
    ):
        super().__init__(
            message=f"Model '{model}' is not available on any provider.",
            error_code="MODEL_NOT_FOUND",
            details={
                "model": model,
                "checked_providers": checked_providers
            },
            request_id=request_id
        )


class BudgetExceededError(GatewayError):
    """Budget would be exceeded."""
    
    def __init__(
        self,
        estimated_cost: float,
        remaining_budget: float,
        request_id: str = None
    ):
        super().__init__(
            message=f"Insufficient budget. Estimated: ${estimated_cost:.4f}, Remaining: ${remaining_budget:.4f}",
            error_code="BUDGET_EXCEEDED",
            details={
                "estimated_cost": estimated_cost,
                "remaining_budget": remaining_budget
            },
            request_id=request_id
        )


class AuthenticationError(GatewayError):
    """Authentication failed."""
    
    def __init__(
        self,
        message: str = "Invalid or missing API key",
        request_id: str = None
    ):
        super().__init__(
            message=message,
            error_code="AUTHENTICATION_ERROR",
            details={},
            request_id=request_id
        )


class RateLimitError(GatewayError):
    """Rate limit exceeded."""
    
    def __init__(
        self,
        retry_after: int = None,
        request_id: str = None
    ):
        details = {}
        if retry_after:
            details["retry_after_seconds"] = retry_after
        
        super().__init__(
            message="Rate limit exceeded. Please slow down.",
            error_code="RATE_LIMIT_EXCEEDED",
            details=details,
            request_id=request_id
        )


class TimeoutError(GatewayError):
    """Request timed out."""
    
    def __init__(
        self,
        timeout_seconds: float,
        provider: str = None,
        request_id: str = None
    ):
        details = {"timeout_seconds": timeout_seconds}
        if provider:
            details["provider"] = provider
        
        super().__init__(
            message=f"Request timed out after {timeout_seconds} seconds",
            error_code="TIMEOUT",
            details=details,
            request_id=request_id
        )


class InternalError(GatewayError):
    """Internal server error."""
    
    def __init__(
        self,
        message: str = "An internal error occurred",
        request_id: str = None
    ):
        super().__init__(
            message=message,
            error_code="INTERNAL_ERROR",
            details={},
            request_id=request_id
        )

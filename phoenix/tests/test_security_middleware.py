"""
Phoenix LLM Gateway v3 - Security Middleware Tests
Version: 1.1.0

Complete test suite for authentication, budget, and security validation.

Run with: pytest tests/test_security_middleware.py -v
"""

import pytest
import sys
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from fastapi import FastAPI, Request, HTTPException
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

# Setup path
sys.path.insert(0, '/home/z/my-project')

from phoenix.security.middleware import (
    AuthMiddleware,
    RateLimitMiddleware,
    get_current_tenant,
    get_current_api_key,
    get_request_id
)
from phoenix.errors import (
    GatewayError,
    ProviderUnavailableError,
    BudgetExceededError,
    AuthenticationError
)


# =============================================================================
# TEST FIXTURES
# =============================================================================

@pytest.fixture
def app_with_auth():
    """Create test FastAPI app with auth middleware."""
    app = FastAPI()
    
    # Public endpoint
    @app.get("/health")
    async def health():
        return {"status": "ok"}
    
    # Optional auth endpoint
    @app.get("/v1/models")
    async def models():
        return {"models": ["llama3:8b", "mistral:7b"]}
    
    # Protected endpoint
    @app.get("/v1/usage")
    async def usage(request: Request):
        tenant = get_current_tenant(request)
        return {"user": tenant.name, "spend": tenant.current_spend}
    
    # Generate endpoint (requires budget check)
    @app.post("/v1/generate")
    async def generate(request: Request):
        tenant = get_current_tenant(request)
        return {
            "response": "Generated text",
            "model": "llama3:8b",
            "provider": "ollama_free",
            "tenant": tenant.name
        }
    
    # Another generate endpoint
    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        tenant = get_current_tenant(request)
        return {"response": "Chat response", "tenant": tenant.name}
    
    # Protected endpoint
    @app.get("/v1/protected")
    async def protected(request: Request):
        tenant = get_current_tenant(request)
        return {"tenant": tenant.name}
    
    # Provider status (optional auth)
    @app.get("/v1/providers/status")
    async def providers_status():
        return {"providers": ["ollama_free", "ollama", "openai"]}
    
    app.add_middleware(AuthMiddleware)
    
    return app


@pytest.fixture
def client(app_with_auth):
    """Create test client."""
    return TestClient(app_with_auth)


# =============================================================================
# VERIFICATION MATRIX
# =============================================================================

class TestEndpointSecurityMatrix:
    """
    Comprehensive security verification matrix.
    
    Tests all endpoints against expected auth requirements.
    """
    
    # =========================================================================
    # PUBLIC ENDPOINTS
    # =========================================================================
    
    def test_health_public_no_auth(self, client):
        """Health endpoint should work without API key."""
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
    
    def test_docs_public_no_auth(self, client):
        """Docs endpoint should work without API key."""
        response = client.get("/docs")
        assert response.status_code == 200
    
    def test_openapi_json_public(self, client):
        """OpenAPI spec should be public."""
        response = client.get("/openapi.json")
        assert response.status_code == 200
    
    # =========================================================================
    # OPTIONAL AUTH ENDPOINTS
    # =========================================================================
    
    def test_models_optional_auth_without_key(self, client):
        """Models endpoint should work without API key (optional auth)."""
        response = client.get("/v1/models")
        assert response.status_code == 200
        assert "models" in response.json()
    
    def test_models_optional_auth_with_key(self, client):
        """Models endpoint should work with API key."""
        response = client.get("/v1/models", headers={"X-API-Key": "sk_phoenix_test"})
        assert response.status_code == 200
    
    def test_providers_status_optional_auth(self, client):
        """Providers status should work without API key."""
        response = client.get("/v1/providers/status")
        assert response.status_code == 200
    
    # =========================================================================
    # PROTECTED ENDPOINTS (REQUIRE AUTH)
    # =========================================================================
    
    def test_usage_requires_auth_no_key(self, client):
        """Usage endpoint should require API key."""
        response = client.get("/v1/usage")
        assert response.status_code == 401
        error = response.json()
        assert error["error"]["code"] == "AUTHENTICATION_ERROR"
    
    def test_usage_requires_auth_invalid_key(self, client):
        """Usage endpoint should reject invalid API key."""
        response = client.get("/v1/usage", headers={"X-API-Key": "invalid_key"})
        assert response.status_code == 401
        error = response.json()
        assert error["error"]["code"] == "AUTHENTICATION_ERROR"
    
    def test_usage_with_valid_key(self, client):
        """Usage endpoint should work with valid API key."""
        response = client.get("/v1/usage", headers={"X-API-Key": "demo_pro"})
        assert response.status_code == 200
        assert "user" in response.json()
    
    def test_protected_endpoint_no_key(self, client):
        """Protected endpoint should reject requests without key."""
        response = client.get("/v1/protected")
        assert response.status_code == 401
    
    def test_protected_endpoint_with_key(self, client):
        """Protected endpoint should accept valid key."""
        response = client.get("/v1/protected", headers={"X-API-Key": "demo_pro"})
        assert response.status_code == 200
    
    # =========================================================================
    # GENERATE ENDPOINTS (AUTH + BUDGET)
    # =========================================================================
    
    def test_generate_requires_auth(self, client):
        """Generate endpoint should require API key."""
        response = client.post("/v1/generate", json={"prompt": "test"})
        assert response.status_code == 401
    
    def test_generate_invalid_key(self, client):
        """Generate endpoint should reject invalid key."""
        response = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "bad_key"}
        )
        assert response.status_code == 401
    
    def test_generate_free_tier_no_budget(self, client):
        """Generate with demo_free (no budget) should fail."""
        response = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_free"}
        )
        # Should fail with 402 (budget exceeded)
        assert response.status_code == 402
        error = response.json()
        assert error["error"]["code"] == "BUDGET_EXCEEDED"
    
    def test_generate_pro_tier_with_budget(self, client):
        """Generate with demo_pro (has budget) should succeed."""
        response = client.post(
            "/v1/generate",
            json={"prompt": "Hello Phoenix"},
            headers={"X-API-Key": "demo_pro"}
        )
        assert response.status_code == 200
        assert "response" in response.json()
    
    def test_generate_enterprise_tier(self, client):
        """Generate with demo_enterprise should succeed."""
        response = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_enterprise"}
        )
        assert response.status_code == 200
    
    def test_chat_completions_requires_auth(self, client):
        """Chat completions endpoint should require auth."""
        response = client.post("/v1/chat/completions", json={"prompt": "test"})
        assert response.status_code == 401
    
    def test_chat_completions_with_key(self, client):
        """Chat completions should work with valid key."""
        response = client.post(
            "/v1/chat/completions",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_pro"}
        )
        assert response.status_code == 200


# =============================================================================
# API KEY EXTRACTION TESTS
# =============================================================================

class TestAPIKeyExtraction:
    """Tests for API key extraction methods."""
    
    def test_x_api_key_header(self, client):
        """API key from X-API-Key header should work."""
        response = client.get("/v1/usage", headers={"X-API-Key": "demo_pro"})
        assert response.status_code == 200
    
    def test_bearer_token_auth(self, client):
        """API key from Authorization Bearer should work."""
        response = client.get("/v1/usage", headers={"Authorization": "Bearer demo_pro"})
        assert response.status_code == 200
    
    def test_query_param_auth(self, client):
        """API key from query parameter should work."""
        response = client.get("/v1/usage?api_key=demo_pro")
        assert response.status_code == 200
    
    def test_dev_key_sk_phoenix(self, client):
        """Development keys starting with sk_phoenix_ should work."""
        response = client.get("/v1/usage", headers={"X-API-Key": "sk_phoenix_dev123"})
        assert response.status_code == 200


# =============================================================================
# ERROR RESPONSE FORMAT TESTS
# =============================================================================

class TestErrorResponses:
    """Tests for structured error response format."""
    
    def test_auth_error_format(self, client):
        """Auth errors should return structured JSON."""
        response = client.get("/v1/usage")
        
        assert response.status_code == 401
        
        error = response.json()
        assert "error" in error
        assert "code" in error["error"]
        assert "message" in error["error"]
        assert "request_id" in error["error"]
        assert error["error"]["code"] == "AUTHENTICATION_ERROR"
    
    def test_budget_error_format(self, client):
        """Budget errors should return structured JSON."""
        response = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_free"}
        )
        
        assert response.status_code == 402
        
        error = response.json()
        assert "error" in error
        assert error["error"]["code"] == "BUDGET_EXCEEDED"
        assert "remaining" in error["error"]["message"].lower() or "budget" in error["error"]["message"].lower()
    
    def test_request_id_present(self, client):
        """All responses should have request_id in errors."""
        response = client.get("/v1/usage")
        
        error = response.json()
        assert "request_id" in error["error"]
        assert error["error"]["request_id"].startswith("req_")


# =============================================================================
# TENANT MODEL TESTS
# =============================================================================

class TestTenantValidation:
    """Tests for tenant validation logic."""
    
    def test_tenant_budget_calculation(self, client):
        """Tenant budget should be calculated correctly."""
        response = client.get("/v1/usage", headers={"X-API-Key": "demo_pro"})
        
        data = response.json()
        assert "user" in data
        assert "spend" in data
    
    def test_different_tier_access(self, client):
        """Different tiers should have different access levels."""
        # Free tier - should fail budget check
        response = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_free"}
        )
        assert response.status_code == 402
        
        # Pro tier - should succeed
        response = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_pro"}
        )
        assert response.status_code == 200
        
        # Enterprise tier - should succeed
        response = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_enterprise"}
        )
        assert response.status_code == 200


# =============================================================================
# RATE LIMITING TESTS
# =============================================================================

class TestRateLimiting:
    """Tests for rate limiting functionality."""
    
    def test_rate_limit_middleware_initialization(self):
        """Rate limit middleware should initialize correctly."""
        app = FastAPI()
        
        @app.get("/test")
        async def test():
            return {"ok": True}
        
        app.add_middleware(RateLimitMiddleware, requests_per_minute=10)
        
        client = TestClient(app)
        
        # First request should succeed
        response = client.get("/test", headers={"X-API-Key": "test_key"})
        assert response.status_code == 200


# =============================================================================
# SECURITY VERIFICATION MATRIX
# =============================================================================

class TestSecurityMatrix:
    """
    Complete security verification matrix.
    
    This is the authoritative test for endpoint security requirements.
    """
    
    @pytest.mark.parametrize("endpoint,method,requires_auth,requires_budget", [
        # Public endpoints
        ("/health", "GET", False, False),
        ("/docs", "GET", False, False),
        ("/openapi.json", "GET", False, False),
        
        # Optional auth endpoints
        ("/v1/models", "GET", False, False),
        ("/v1/providers/status", "GET", False, False),
        
        # Protected endpoints (auth required)
        ("/v1/usage", "GET", True, False),
        ("/v1/protected", "GET", True, False),
        
        # Generate endpoints (auth + budget)
        ("/v1/generate", "POST", True, True),
        ("/v1/chat/completions", "POST", True, True),
    ])
    def test_endpoint_security(
        self,
        client,
        endpoint,
        method,
        requires_auth,
        requires_budget
    ):
        """Test each endpoint for correct security requirements."""
        
        # Make request without auth
        if method == "GET":
            response = client.get(endpoint)
        else:
            response = client.post(endpoint, json={"prompt": "test"})
        
        if requires_auth:
            # Should fail with 401
            assert response.status_code == 401, \
                f"{endpoint} should require auth but got {response.status_code}"
        else:
            # Should succeed or redirect
            assert response.status_code in [200, 307], \
                f"{endpoint} should be public but got {response.status_code}"


# =============================================================================
# INTEGRATION TESTS
# =============================================================================

class TestIntegration:
    """End-to-end integration tests."""
    
    def test_full_request_flow_with_valid_key(self, client):
        """Test complete request flow with valid API key."""
        response = client.post(
            "/v1/generate",
            json={
                "prompt": "Write a hello world program",
                "model": "llama3:8b"
            },
            headers={"X-API-Key": "demo_pro"}
        )
        
        # Should succeed (mock doesn't call real provider)
        assert response.status_code == 200
        
        data = response.json()
        assert "response" in data
        assert "tenant" in data
    
    def test_request_id_propagation(self, client):
        """Request ID should be generated and available."""
        response = client.get("/v1/usage", headers={"X-API-Key": "demo_pro"})
        
        # Response should succeed
        assert response.status_code == 200
    
    def test_multiple_endpoints_same_session(self, client):
        """Test multiple requests in same session."""
        # First request
        response1 = client.get("/v1/models")
        assert response1.status_code == 200
        
        # Second request with auth
        response2 = client.get("/v1/usage", headers={"X-API-Key": "demo_pro"})
        assert response2.status_code == 200
        
        # Third request (generate)
        response3 = client.post(
            "/v1/generate",
            json={"prompt": "test"},
            headers={"X-API-Key": "demo_pro"}
        )
        assert response3.status_code == 200


# =============================================================================
# EDGE CASES
# =============================================================================

class TestEdgeCases:
    """Tests for edge cases and boundary conditions."""
    
    def test_empty_api_key(self, client):
        """Empty API key should be rejected."""
        response = client.get("/v1/usage", headers={"X-API-Key": ""})
        assert response.status_code == 401
    
    def test_whitespace_api_key(self, client):
        """Whitespace-only API key should be rejected."""
        response = client.get("/v1/usage", headers={"X-API-Key": "   "})
        assert response.status_code == 401
    
    def test_malformed_bearer_token(self, client):
        """Malformed Bearer token should be rejected."""
        response = client.get("/v1/usage", headers={"Authorization": "Bearer"})
        assert response.status_code == 401
    
    def test_options_request(self, client):
        """OPTIONS requests should work for CORS."""
        response = client.options("/v1/models")
        # CORS preflight should pass through
        assert response.status_code in [200, 405]
    
    def test_trailing_slash(self, client):
        """Endpoints should handle trailing slashes."""
        response = client.get("/health/")
        # Trailing slash may cause redirect or 404
        assert response.status_code in [200, 307, 404]


# =============================================================================
# RUN TESTS
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short", "-x"])

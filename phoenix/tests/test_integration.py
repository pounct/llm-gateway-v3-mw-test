"""
Phoenix LLM Gateway v2 - Integration Tests
Version: 1.1.0

Test scenarios for the stabilized gateway with OllamaFreeAPI integration.
"""

import asyncio
import pytest
from unittest.mock import Mock, AsyncMock, patch

# Import gateway components
from phoenix.llm.providers.ollama_free_provider import OllamaFreeProvider
from phoenix.llm.providers.registry import ProviderPool
from phoenix.llm.routing.smart_router import SmartRouter
from phoenix.llm.routing.classifier import PromptClassifier
from phoenix.errors import (
    ProviderUnavailableError,
    BudgetExceededError
)


# =============================================================================
# TEST CONFIGURATION
# =============================================================================

class TestConfig:
    """Test configuration."""
    
    FALLBACK_CHAIN = ["ollama_free", "ollama", "openai"]
    TIMEOUT = 20.0
    BUDGET_LIMIT = 5.0


# =============================================================================
# PROVIDER TESTS
# =============================================================================

class TestOllamaFreeProvider:
    """Tests for OllamaFreeAPI provider."""
    
    @pytest.fixture
    def provider(self):
        """Create provider instance."""
        return OllamaFreeProvider()
    
    @pytest.mark.asyncio
    async def test_generate_basic(self, provider):
        """Test basic generation."""
        with patch.object(provider, '_get_client') as mock_client:
            mock_client.return_value.chat.return_value = "Hello! How can I help?"
            
            result = await provider.generate(
                prompt="Hello",
                model="llama3.2:latest"
            )
            
            assert "response" in result
            assert result["provider"] == "ollama_free"
            assert result["cached"] == False
    
    @pytest.mark.asyncio
    async def test_model_availability(self, provider):
        """Test model availability check."""
        with patch.object(provider, '_get_client') as mock_client:
            mock_client.return_value.list_models.return_value = [
                {"name": "llama3.2:latest"},
                {"name": "mistral:7b"},
                {"name": "codellama:7b"}
            ]
            
            models = await provider.get_available_models(force_refresh=True)
            
            assert "llama3.2:latest" in models
            assert len(models) >= 1
    
    @pytest.mark.asyncio
    async def test_health_check(self, provider):
        """Test health check."""
        with patch.object(provider, '_get_client') as mock_client:
            mock_client.return_value.list_models.return_value = [
                {"name": "llama3.2:latest"}
            ]
            
            assert provider.health_check() == True


# =============================================================================
# ROUTER TESTS
# =============================================================================

class TestSmartRouter:
    """Tests for smart router."""
    
    @pytest.fixture
    def router(self):
        """Create router instance."""
        return SmartRouter(budget_limit=TestConfig.BUDGET_LIMIT)
    
    def test_intent_classification(self, router):
        """Test intent classification."""
        # Code
        provider, model = router.route("Write a Python function to sort a list")
        assert provider in ["ollama_free", "ollama", "openai"]
        
        # Creative
        provider, model = router.route("Write a poem about AI")
        assert provider in ["ollama_free", "ollama", "openai"]
        
        # Simple
        provider, model = router.route("What is machine learning?")
        assert provider in ["ollama_free", "ollama", "openai"]
    
    def test_fallback_chain_generation(self, router):
        """Test fallback chain generation."""
        chain = router.route_with_fallback(
            prompt="Write code",
            excluded_providers=["openai"]
        )
        
        # Should not include openai
        providers = [p for p, _ in chain]
        assert "openai" not in providers
        
        # Should have at least one option
        assert len(chain) >= 1


class TestPromptClassifier:
    """Tests for prompt classifier."""
    
    def test_code_detection(self):
        """Test code intent detection."""
        assert PromptClassifier.classify("Write a Python function") == "code"
        assert PromptClassifier.classify("Debug this Java code") == "code"
        assert PromptClassifier.classify("Fix the bug in my script") == "code"
    
    def test_creative_detection(self):
        """Test creative intent detection."""
        assert PromptClassifier.classify("Write a story about robots") == "creative"
        assert PromptClassifier.classify("Create a poem") == "creative"
    
    def test_simple_detection(self):
        """Test simple intent detection."""
        assert PromptClassifier.classify("Explain quantum computing") == "simple"
        assert PromptClassifier.classify("Translate to French") == "simple"
    
    def test_general_fallback(self):
        """Test general intent fallback."""
        assert PromptClassifier.classify("Hello there") == "general"


# =============================================================================
# ERROR HANDLING TESTS
# =============================================================================

class TestErrorHandling:
    """Tests for error handling."""
    
    def test_provider_unavailable_error(self):
        """Test provider unavailable error."""
        error = ProviderUnavailableError(
            attempted_providers=["ollama_free", "ollama", "openai"],
            last_error="Connection timeout"
        )
        
        assert error.error_code == "PROVIDERS_UNAVAILABLE"
        assert "ollama_free" in error.details["attempted_providers"]
        
        error_dict = error.to_dict()
        assert "error" in error_dict
        assert error_dict["error"]["code"] == "PROVIDERS_UNAVAILABLE"
    
    def test_budget_exceeded_error(self):
        """Test budget exceeded error."""
        error = BudgetExceededError(
            estimated_cost=0.05,
            remaining_budget=0.01
        )
        
        assert error.error_code == "BUDGET_EXCEEDED"
        assert error.details["estimated_cost"] == 0.05


# =============================================================================
# RUN TESTS
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])

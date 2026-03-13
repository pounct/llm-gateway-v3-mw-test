"""
Phoenix LLM Gateway - Provider Registry
Version: 1.1.0 (v2 - with OllamaFreeAPI)

FEATURES:
- ProviderPool class with lifecycle management
- Model-Level Health Check integration
- OllamaFreeAPI as primary/fallback provider
- Smart fallback chain with exclusions
"""

from typing import Dict, Any, List, Optional
import os
import asyncio

from .smart_ollama_provider import SmartOllamaProvider
from .ollama_free_provider import OllamaFreeProvider
from .openai_provider import OpenAIProvider
from ..monitoring.model_availability import ModelAvailabilityTracker


# =============================================================================
# FALLBACK CHAIN CONFIGURATION
# =============================================================================

# Default fallback order (can be customized)
DEFAULT_FALLBACK_CHAIN = [
    ("ollama_free", "Free tier - 50+ models, auto load-balanced"),
    ("ollama", "Self-hosted Ollama servers"),
    ("openai", "OpenAI GPT models (paid)")
]


class ProviderPool:
    """
    Thread-safe provider pool with fallback chain support.
    
    Providers are tried in order:
    1. ollama_free - OllamaFreeAPI (free, distributed)
    2. ollama - Self-hosted Ollama servers
    3. openai - OpenAI API (paid fallback)
    """
    
    def __init__(self, config=None):
        self._providers: Dict[str, Any] = {}
        self._config = config
        self._initialized = False
        self._servers_data: List[Dict] = []
        
        # Model availability tracker (for self-hosted Ollama)
        self._model_tracker: Optional[ModelAvailabilityTracker] = None
        
        # Fallback chain configuration
        self._fallback_chain = DEFAULT_FALLBACK_CHAIN
    
    # =========================================================================
    # INITIALIZATION
    # =========================================================================
    
    async def initialize(self, servers_data: List[Dict] = None):
        """
        Initialize all providers.
        
        Args:
            servers_data: List of self-hosted Ollama server configs
        """
        if self._initialized:
            return
            
        self._servers_data = servers_data or []
        
        # Initialize model availability tracker for self-hosted Ollama
        if self._servers_data:
            self._model_tracker = ModelAvailabilityTracker(
                refresh_interval_minutes=10,
                max_failures_before_unavailable=3,
                request_timeout_seconds=5.0
            )
            await self._model_tracker.initialize(self._servers_data)
        
        # Pre-initialize OllamaFreeAPI (it's free and always available)
        self._providers["ollama_free"] = OllamaFreeProvider()
        await self._providers["ollama_free"].get_available_models()
        
        self._initialized = True
        print(f"🏊 Provider pool initialized")
        print(f"   Fallback chain: {[p[0] for p in self._fallback_chain]}")
    
    # =========================================================================
    # PROVIDER ACCESS
    # =========================================================================
    
    def get_provider(self, provider_name: str) -> Any:
        """
        Get a provider instance by name.
        
        Uses lazy initialization for non-free providers.
        """
        if not self._initialized:
            raise RuntimeError("ProviderPool not initialized. Call initialize() first.")
        
        # Check cache
        if provider_name in self._providers:
            return self._providers[provider_name]
        
        # Create provider
        provider = self._create_provider(provider_name)
        self._providers[provider_name] = provider
        return provider
    
    def _create_provider(self, provider_name: str) -> Any:
        """Create a new provider instance."""
        
        if provider_name == "ollama_free":
            return OllamaFreeProvider()
        
        if provider_name == "openai":
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise ValueError("OPENAI_API_KEY not found in environment variables.")
            return OpenAIProvider(api_key=api_key)
        
        if provider_name == "ollama":
            if not self._servers_data:
                from ..data.loader import load_all_servers
                self._servers_data = load_all_servers("phoenix/data")
            
            if not self._servers_data:
                raise ValueError("No server data for self-hosted Ollama.")
            
            provider = SmartOllamaProvider(servers_data=self._servers_data)
            
            if self._model_tracker:
                provider.set_model_tracker(self._model_tracker)
            
            return provider
        
        raise ValueError(f"Unknown provider: {provider_name}")
    
    # =========================================================================
    # FALLBACK EXECUTION
    # =========================================================================
    
    async def execute_with_fallback(
        self,
        prompt: str,
        model: str,
        excluded_providers: List[str] = None,
        timeout_per_provider: float = 20.0
    ) -> Dict[str, Any]:
        """
        Execute generation with automatic fallback.
        
        NEVER retries a provider that already failed.
        
        Args:
            prompt: User prompt
            model: Target model
            excluded_providers: Providers to skip
            timeout_per_provider: Max time per provider
            
        Returns:
            Generation result with provider info
            
        Raises:
            ProviderUnavailableError: If all providers fail
        """
        from ..errors import ProviderUnavailableError
        
        excluded = set(excluded_providers or [])
        attempted = []
        last_error = None
        
        for provider_name, description in self._fallback_chain:
            if provider_name in excluded:
                continue
            
            attempted.append(provider_name)
            
            try:
                provider = self.get_provider(provider_name)
                
                # Check model availability for this provider
                if not self._check_model_availability(provider_name, model):
                    print(f"⚠️ Model {model} not available on {provider_name}")
                    continue
                
                # Execute with timeout
                result = await asyncio.wait_for(
                    provider.generate(prompt=prompt, model=model),
                    timeout=timeout_per_provider
                )
                
                # Add metadata
                result["provider_used"] = provider_name
                result["fallback_chain"] = attempted
                
                print(f"✅ Success on {provider_name}")
                return result
                
            except asyncio.TimeoutError:
                last_error = f"Timeout on {provider_name}"
                print(f"⏱️ {last_error}")
                continue
                
            except Exception as e:
                last_error = str(e)
                print(f"❌ {provider_name} failed: {e}")
                continue
        
        # All providers failed
        raise ProviderUnavailableError(
            attempted_providers=attempted,
            last_error=last_error
        )
    
    def _check_model_availability(self, provider_name: str, model: str) -> bool:
        """Check if a model is available on a provider."""
        
        if provider_name == "ollama_free":
            provider = self._providers.get("ollama_free")
            if provider:
                return provider.is_model_available(model)
            return True  # Assume available
        
        if provider_name == "ollama" and self._model_tracker:
            return self._model_tracker.is_model_available(model)
        
        # OpenAI: assume all models available
        return True
    
    # =========================================================================
    # MODEL TRACKING
    # =========================================================================
    
    def get_model_tracker(self) -> Optional[ModelAvailabilityTracker]:
        """Get the model availability tracker."""
        return self._model_tracker
    
    def record_model_failure(self, provider_name: str, model: str, server_id: str = None):
        """Record a model failure."""
        if provider_name == "ollama" and self._model_tracker and server_id:
            self._model_tracker.record_model_failure(server_id, model)
    
    def record_model_success(self, provider_name: str, model: str, server_id: str = None):
        """Record a model success."""
        if provider_name == "ollama" and self._model_tracker and server_id:
            self._model_tracker.record_model_success(server_id, model)
    
    # =========================================================================
    # HEALTH & STATS
    # =========================================================================
    
    def is_healthy(self) -> bool:
        """Check if at least one provider is available."""
        if not self._initialized:
            return False
        
        # OllamaFreeAPI should always be available
        return True
    
    async def get_all_available_models(self) -> Dict[str, List[str]]:
        """
        Get available models from all providers.
        
        Returns:
            Dict mapping provider name to list of models
        """
        result = {}
        
        # OllamaFreeAPI
        if "ollama_free" in self._providers:
            models = await self._providers["ollama_free"].get_available_models()
            result["ollama_free"] = models
        
        # Self-hosted Ollama
        if self._model_tracker:
            result["ollama"] = list(self._model_tracker.get_available_models())
        
        # OpenAI (known models)
        result["openai"] = ["gpt-4", "gpt-4-turbo", "gpt-3.5-turbo"]
        
        return result
    
    def get_stats(self) -> Dict[str, Any]:
        """Get pool statistics."""
        stats = {
            "initialized": self._initialized,
            "providers_cached": list(self._providers.keys()),
            "fallback_chain": [p[0] for p in self._fallback_chain],
            "servers_registered": len(self._servers_data)
        }
        
        if self._model_tracker:
            stats["model_tracker"] = self._model_tracker.get_stats()
        
        return stats
    
    async def cleanup(self):
        """Cleanup all providers."""
        if self._model_tracker:
            await self._model_tracker.shutdown()
        
        self._providers.clear()
        self._initialized = False
        print("🧹 Provider pool cleaned up")


# =============================================================================
# MODULE-LEVEL FUNCTIONS (Legacy Compatibility)
# =============================================================================

_global_pool: Optional[ProviderPool] = None


def get_provider(provider_name: str) -> Any:
    """Get a provider (uses global pool)."""
    global _global_pool
    
    if _global_pool is None:
        _global_pool = ProviderPool()
        _global_pool._initialized = True
    
    return _global_pool.get_provider(provider_name)


def set_global_pool(pool: ProviderPool):
    """Set the global pool."""
    global _global_pool
    _global_pool = pool


def get_model_tracker() -> Optional[ModelAvailabilityTracker]:
    """Get the global model tracker."""
    global _global_pool
    if _global_pool:
        return _global_pool.get_model_tracker()
    return None

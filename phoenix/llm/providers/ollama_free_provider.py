"""
Phoenix LLM Gateway - OllamaFreeAPI Provider
Version: 1.1.0

Integration with OllamaFreeAPI (https://github.com/mfoud444/ollamafreeapi)
- Free distributed API for Ollama LLMs
- 50+ models available
- Auto load-balanced across global nodes
- No API keys required for free tier
"""

import time
import asyncio
from typing import Dict, Any, Generator, Optional, List, Set
from .base_provider import BaseLLMProvider


class OllamaFreeProvider(BaseLLMProvider):
    """
    Provider for OllamaFreeAPI - Free distributed Ollama gateway.
    
    Features:
    - Zero-configuration access to 50+ models
    - Auto load-balanced across global nodes
    - No API keys required (free tier)
    - Built-in health checking and model discovery
    """
    
    # Default base URL for OllamaFreeAPI
    DEFAULT_BASE_URL = "https://ollamafreeapi.com"
    
    def __init__(
        self,
        base_url: str = None,
        timeout_seconds: float = 30.0,
        api_key: str = None  # Optional for premium tier
    ):
        self.base_url = base_url or self.DEFAULT_BASE_URL
        self.timeout = timeout_seconds
        self.api_key = api_key
        self._client = None
        self._available_models: Optional[Set[str]] = None
        self._models_last_checked: float = 0
        self._models_cache_ttl: int = 300  # 5 minutes
    
    def _get_client(self):
        """Lazy load the OllamaFreeAPI client."""
        if self._client is None:
            try:
                from ollamafreeapi import OllamaFreeAPI
                
                if self.api_key:
                    self._client = OllamaFreeAPI(api_key=self.api_key)
                else:
                    self._client = OllamaFreeAPI()
                    
            except ImportError:
                raise ImportError(
                    "ollamafreeapi not installed. "
                    "Run: pip install ollamafreeapi"
                )
        return self._client
    
    # =========================================================================
    # MAIN INTERFACE
    # =========================================================================
    
    async def generate(self, prompt: str, model: str, **kwargs) -> Dict[str, Any]:
        """
        Generate text using OllamaFreeAPI.
        
        Args:
            prompt: User prompt
            model: Model name (e.g., "llama3.2:latest", "mistral:7b")
            **kwargs: Additional options
            
        Returns:
            Generation result dict
        """
        start = time.time()
        client = self._get_client()
        
        # Normalize model name
        model = self._normalize_model(model)
        
        try:
            # Run sync call in thread pool
            response = await asyncio.to_thread(
                client.chat,
                model_name=model,
                prompt=prompt
            )
            
            latency = (time.time() - start) * 1000
            
            return {
                "response": response,
                "latency_ms": latency,
                "provider": "ollama_free",
                "model": model,
                "cached": False,
                "usage": {
                    "input_tokens": self._estimate_tokens(prompt),
                    "output_tokens": self._estimate_tokens(response)
                }
            }
            
        except Exception as e:
            latency = (time.time() - start) * 1000
            raise self._wrap_error(e, model, latency)

    def stream(self, prompt: str, model: Optional[str] = None) -> Generator[str, None, None]:
        """
        Stream response from OllamaFreeAPI.
        
        Note: This is a sync generator, should be run in thread pool.
        """
        client = self._get_client()
        model = self._normalize_model(model or "llama3.2:latest")
        
        try:
            for chunk in client.stream_chat(
                model_name=model,
                prompt=prompt
            ):
                yield chunk
        except Exception as e:
            yield f"[ERROR] {str(e)}"

    def health_check(self) -> bool:
        """
        Check if OllamaFreeAPI is available.
        
        Returns:
            True if service is healthy
        """
        try:
            client = self._get_client()
            models = client.list_models()
            return len(models) > 0
        except Exception:
            return False
    
    # =========================================================================
    # MODEL DISCOVERY
    # =========================================================================
    
    async def get_available_models(self, force_refresh: bool = False) -> List[str]:
        """
        Get list of available models from OllamaFreeAPI.
        
        Uses caching to avoid repeated API calls.
        
        Args:
            force_refresh: Force refresh the model list
            
        Returns:
            List of available model names
        """
        now = time.time()
        
        # Check cache
        if not force_refresh and self._available_models:
            if now - self._models_last_checked < self._models_cache_ttl:
                return list(self._available_models)
        
        # Fetch from API
        try:
            client = self._get_client()
            models = await asyncio.to_thread(client.list_models)
            
            # Extract model names
            self._available_models = {
                m.get("name", m.get("model", ""))
                for m in models
                if m.get("name") or m.get("model")
            }
            self._models_last_checked = now
            
            print(f"📋 OllamaFreeAPI: {len(self._available_models)} models available")
            return list(self._available_models)
            
        except Exception as e:
            print(f"⚠️ Failed to fetch models from OllamaFreeAPI: {e}")
            return list(self._available_models) if self._available_models else []
    
    def is_model_available(self, model: str) -> bool:
        """
        Check if a specific model is available.
        
        Args:
            model: Model name to check
            
        Returns:
            True if model is available
        """
        if not self._available_models:
            return True  # Unknown, assume available
        
        normalized = self._normalize_model(model)
        
        for available in self._available_models:
            if normalized in available.lower() or available.lower() in normalized:
                return True
        
        return False
    
    # =========================================================================
    # SERVER INFO
    # =========================================================================
    
    async def get_server_info(self) -> Dict[str, Any]:
        """
        Get information about OllamaFreeAPI servers.
        
        Returns:
            Dict with server statistics
        """
        try:
            client = self._get_client()
            
            # Get available models as proxy for server health
            models = await self.get_available_models()
            
            return {
                "provider": "ollama_free",
                "base_url": self.base_url,
                "models_available": len(models),
                "healthy": len(models) > 0,
                "requires_auth": bool(self.api_key)
            }
            
        except Exception as e:
            return {
                "provider": "ollama_free",
                "base_url": self.base_url,
                "healthy": False,
                "error": str(e)
            }
    
    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================
    
    def _normalize_model(self, model: str) -> str:
        """Normalize model name for consistency."""
        if not model:
            return "llama3.2:latest"
        
        # Remove whitespace
        model = model.strip()
        
        # Add :latest if no tag specified
        if ":" not in model:
            model = f"{model}:latest"
        
        return model
    
    def _estimate_tokens(self, text: str) -> int:
        """Estimate token count from text."""
        if not text:
            return 0
        # Rough estimate: ~4 chars per token
        return int(len(text) / 4)
    
    def _wrap_error(self, error: Exception, model: str, latency_ms: float) -> Exception:
        """Wrap error with context."""
        error_msg = str(error).lower()
        
        if "timeout" in error_msg:
            return TimeoutError(f"OllamaFreeAPI timeout for model {model}")
        
        if "not found" in error_msg or "404" in error_msg:
            return ValueError(f"Model '{model}' not found on OllamaFreeAPI")
        
        if "rate limit" in error_msg or "429" in error_msg:
            return ConnectionError(f"OllamaFreeAPI rate limited")
        
        if "connection" in error_msg or "network" in error_msg:
            return ConnectionError(f"OllamaFreeAPI connection failed: {error}")
        
        # Generic error
        return Exception(f"OllamaFreeAPI error for {model}: {error}")


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

async def generate_free(prompt: str, model: str = "llama3.2:latest") -> str:
    """
    Quick generation using OllamaFreeAPI.
    
    Args:
        prompt: User prompt
        model: Model name
        
    Returns:
        Generated text
    """
    provider = OllamaFreeProvider()
    result = await provider.generate(prompt, model)
    return result["response"]


async def list_free_models() -> List[str]:
    """
    List available models on OllamaFreeAPI.
    
    Returns:
        List of model names
    """
    provider = OllamaFreeProvider()
    return await provider.get_available_models()

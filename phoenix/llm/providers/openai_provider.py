"""
Phoenix LLM Gateway - OpenAI Provider
Version: 1.1.0
"""

import time
from typing import Dict, Any, Generator, Optional

from .base_provider import BaseLLMProvider


class OpenAIProvider(BaseLLMProvider):
    """
    OpenAI provider implementation.
    
    Stateless - creates new client on each request.
    All OpenAI models are assumed available.
    """

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._client = None
    
    def _get_client(self):
        """Lazy load the OpenAI client."""
        if self._client is None:
            from openai import AsyncOpenAI
            self._client = AsyncOpenAI(api_key=self.api_key)
        return self._client

    async def generate(self, prompt: str, model: str, **kwargs) -> Dict[str, Any]:
        """
        Generate text using OpenAI API.
        
        Args:
            prompt: User prompt
            model: Model name (e.g., "gpt-4", "gpt-3.5-turbo")
            **kwargs: Additional options (temperature, etc.)
            
        Returns:
            Generation result dict
        """
        start = time.time()
        client = self._get_client()
        
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=kwargs.get("temperature", 0.7),
            max_tokens=kwargs.get("max_tokens", None)
        )

        latency = (time.time() - start) * 1000

        return {
            "response": response.choices[0].message.content,
            "latency_ms": latency,
            "provider": "openai",
            "model": model,
            "cached": False,
            "usage": {
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens
            }
        }

    def stream(self, prompt: str, model: Optional[str] = None) -> Generator[str, None, None]:
        """Streaming not implemented for OpenAI in this version."""
        yield "Streaming not implemented for OpenAI provider"

    def health_check(self) -> bool:
        """OpenAI is assumed healthy if API key is set."""
        return bool(self.api_key)

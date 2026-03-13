"""
Phoenix LLM Gateway - Base Provider Interface
Version: 1.1.0
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Generator, Optional


class BaseLLMProvider(ABC):
    """
    Interface abstraite pour tous les fournisseurs LLM.
    Phoenix ne dépendra jamais d'une implémentation concrète.
    """

    @abstractmethod
    async def generate(self, prompt: str, model: str, **kwargs) -> Dict[str, Any]:
        """
        Génération asynchrone (non-streaming).
        
        Returns:
            Dict with at minimum:
            - response: str
            - latency_ms: float
            - provider: str
            - model: str
            - cached: bool
            - usage: dict (input_tokens, output_tokens)
        """
        pass

    @abstractmethod
    def stream(self, prompt: str, model: Optional[str] = None) -> Generator[str, None, None]:
        """
        Génération en streaming.
        """
        pass

    @abstractmethod
    def health_check(self) -> bool:
        """
        Vérifie si le provider est opérationnel.
        """
        pass

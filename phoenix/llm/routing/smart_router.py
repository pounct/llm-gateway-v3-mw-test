"""
Phoenix LLM Gateway - Smart Router
Version: 1.1.0 (v2 - with OllamaFreeAPI)

FEATURES:
- Model-Level Health Check integration
- Provider-aware routing
- Fallback chain support
- Cost-aware model selection
"""

import os
import json
from typing import Tuple, Optional, List, Dict, Any

from .classifier import PromptClassifier, CAPABILITY_MAP
from ..monitoring.model_availability import ModelAvailabilityTracker
from ..providers.registry import get_provider


class SmartRouter:
    """
    Intelligent router with provider and model awareness.
    
    Routes requests based on:
    1. Prompt intent (code, creative, simple, general)
    2. Model availability per provider
    3. Cost considerations
    4. Provider health status
    """
    
    # Provider priority (can be configured)
    PROVIDER_PRIORITY = [
        ("ollama_free", 1),   # Free, always available
        ("ollama", 2),        # Self-hosted
        ("openai", 3)         # Paid fallback
    ]
    
    def __init__(
        self,
        budget_limit: float = 10.0,
        storage_path: str = "phoenix/runtime/router_state.json"
    ):
        self.budget_limit = budget_limit
        self.storage_path = storage_path
        self.classifier = PromptClassifier()
        self._model_tracker: Optional[ModelAvailabilityTracker] = None
        
        # Weights for scoring
        self.weights = {
            "performance": 0.4,
            "reliability": 0.3,
            "cost": 0.3
        }
        
        self.load_state()
    
    def set_model_tracker(self, tracker: ModelAvailabilityTracker):
        """Inject the model availability tracker."""
        self._model_tracker = tracker
    
    # =========================================================================
    # MAIN ROUTING LOGIC
    # =========================================================================
    
    def route(
        self,
        prompt: str,
        preferred_provider: str = None,
        preferred_model: str = None
    ) -> Tuple[str, str]:
        """
        Route a prompt to the best provider and model.
        
        Args:
            prompt: User prompt
            preferred_provider: Force a specific provider (optional)
            preferred_model: Force a specific model (optional)
            
        Returns:
            Tuple of (provider_name, model_name)
        """
        # If explicit model requested, try to honor it
        if preferred_model:
            provider = preferred_provider or self._find_provider_for_model(preferred_model)
            if provider and self._is_model_available(provider, preferred_model):
                return provider, preferred_model
        
        # Classify intent
        intent = self.classifier.classify(prompt)
        candidates = CAPABILITY_MAP.get(intent, CAPABILITY_MAP["general"])
        
        print(f"🎯 Intent: {intent} → Candidates: {candidates[:3]}...")
        
        # Find first available model on any provider
        for model in candidates:
            provider = self._find_available_provider(model)
            if provider:
                print(f"   ✓ Routed to {provider}/{model}")
                return provider, model
        
        # Fallback: OllamaFreeAPI with default model
        print("⚠️ No preferred models available, using default fallback")
        return "ollama_free", "llama3.2:latest"
    
    # =========================================================================
    # PROVIDER SELECTION
    # =========================================================================
    
    def _find_available_provider(self, model: str) -> Optional[str]:
        """
        Find a provider that has the requested model.
        
        Checks providers in priority order.
        """
        for provider, _ in self.PROVIDER_PRIORITY:
            if self._is_model_available(provider, model):
                return provider
        return None
    
    def _find_provider_for_model(self, model: str) -> Optional[str]:
        """Infer the best provider for a model name."""
        model_lower = model.lower()
        
        # OpenAI models
        if any(name in model_lower for name in ["gpt-", "gpt4", "gpt3"]):
            return "openai"
        
        # Default to OllamaFreeAPI (free tier)
        return "ollama_free"
    
    def _is_model_available(self, provider: str, model: str) -> bool:
        """Check if a model is available on a provider."""
        
        if provider == "ollama_free":
            # OllamaFreeAPI has 50+ models, assume available
            # In production, would check actual availability
            return True
        
        if provider == "ollama" and self._model_tracker:
            return self._model_tracker.is_model_available(model)
        
        if provider == "openai":
            # OpenAI manages its own availability
            return True
        
        return False
    
    # =========================================================================
    # ADVANCED ROUTING
    # =========================================================================
    
    def route_with_fallback(
        self,
        prompt: str,
        preferred_provider: str = None,
        preferred_model: str = None,
        excluded_providers: List[str] = None
    ) -> List[Tuple[str, str]]:
        """
        Get a fallback chain of (provider, model) pairs.
        
        Useful for pre-planning fallback strategy.
        
        Args:
            prompt: User prompt
            preferred_provider: Force specific provider
            preferred_model: Force specific model
            excluded_providers: Providers to skip
            
        Returns:
            List of (provider, model) tuples to try in order
        """
        excluded = set(excluded_providers or [])
        chain = []
        
        # Get primary route
        primary_provider, primary_model = self.route(
            prompt, preferred_provider, preferred_model
        )
        
        if primary_provider not in excluded:
            chain.append((primary_provider, primary_model))
        
        # Add fallbacks
        for provider, _ in self.PROVIDER_PRIORITY:
            if provider in excluded:
                continue
            if provider == primary_provider:
                continue
            
            # Find an available model for this provider
            intent = self.classifier.classify(prompt)
            candidates = CAPABILITY_MAP.get(intent, CAPABILITY_MAP["general"])
            
            for model in candidates:
                if self._is_model_available(provider, model):
                    chain.append((provider, model))
                    break
        
        return chain
    
    def get_models_for_intent(self, intent: str) -> List[str]:
        """Get candidate models for an intent."""
        return CAPABILITY_MAP.get(intent, CAPABILITY_MAP["general"])
    
    # =========================================================================
    # STATE MANAGEMENT
    # =========================================================================
    
    def load_state(self):
        """Load router state from disk."""
        if os.path.exists(self.storage_path):
            try:
                with open(self.storage_path, "r") as f:
                    data = json.load(f)
                    self.budget_limit = data.get("budget_limit", self.budget_limit)
                    if "weights" in data:
                        self.weights.update(data["weights"])
            except Exception as e:
                print(f"⚠️ Error loading router state: {e}")
    
    def save_state(self):
        """Save router state to disk."""
        try:
            os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)
            with open(self.storage_path, "w") as f:
                json.dump({
                    "budget_limit": self.budget_limit,
                    "weights": self.weights
                }, f, indent=2)
        except Exception as e:
            print(f"⚠️ Error saving router state: {e}")
    
    # =========================================================================
    # CONFIGURATION
    # =========================================================================
    
    def set_weights(self, performance: float, reliability: float, cost: float):
        """Set scoring weights (must sum to 1.0)."""
        total = performance + reliability + cost
        if abs(total - 1.0) > 0.01:
            raise ValueError(f"Weights must sum to 1.0, got {total}")
        
        self.weights = {
            "performance": performance,
            "reliability": reliability,
            "cost": cost
        }
        self.save_state()
    
    def set_budget(self, budget: float):
        """Set budget limit."""
        self.budget_limit = budget
        self.save_state()
    
    def set_provider_priority(self, priority: List[Tuple[str, int]]):
        """
        Set custom provider priority.
        
        Args:
            priority: List of (provider_name, priority_score) tuples
                     Lower score = higher priority
        """
        self.PROVIDER_PRIORITY = sorted(priority, key=lambda x: x[1])

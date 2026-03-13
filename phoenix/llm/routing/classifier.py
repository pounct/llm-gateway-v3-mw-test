"""
Phoenix LLM Gateway - Prompt Classifier
Version: 1.1.0

Simple rule-based classification for prompt intent.
"""

from typing import List


class PromptClassifier:
    """
    Classification simple et rapide pour déterminer le type de tâche.
    """
    
    @staticmethod
    def classify(prompt: str) -> str:
        """Classify prompt into an intent category."""
        prompt_lower = prompt.lower()
        
        # Code-related
        if any(kw in prompt_lower for kw in [
            "code", "fonction", "python", "java", "bug", "script",
            "program", "function", "debug", "implement", "algorithm"
        ]):
            return "code"
        
        # Creative writing
        if any(kw in prompt_lower for kw in [
            "écrire", "histoire", "poème", "créatif", "blog",
            "write", "story", "poem", "creative", "article"
        ]):
            return "creative"
        
        # Simple tasks
        if any(kw in prompt_lower for kw in [
            "résumer", "traduire", "expliquer", "simple",
            "summarize", "translate", "explain", "what is"
        ]):
            return "simple"
        
        # Default
        return "general"


# Mapping des capacités: intent -> list of capable models (in preference order)
CAPABILITY_MAP: dict = {
    "code": [
        "deepseek-coder",
        "codestral",
        "gpt-4",
        "gpt-3.5-turbo",
        "llama3:70b",
        "llama3:8b"
    ],
    "creative": [
        "claude-3-opus",
        "gpt-4",
        "llama3:70b",
        "mistral:7b"
    ],
    "simple": [
        "llama3:8b",
        "gpt-3.5-turbo",
        "mistral:7b",
        "llama3.2:latest"
    ],
    "general": [
        "llama3:8b",
        "gpt-3.5-turbo",
        "mistral:7b",
        "llama3.2:latest"
    ]
}

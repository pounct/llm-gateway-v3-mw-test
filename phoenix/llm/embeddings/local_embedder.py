"""
Phoenix LLM Gateway - Local Embedder
Version: 1.1.0

Uses SentenceTransformer for local embeddings.
"""

from typing import List, Optional


class LocalEmbedder:
    """
    Utilise un modèle local léger pour générer les embeddings.
    'all-MiniLM-L6-v2' est un excellent compromis vitesse/performance.
    """
    
    def __init__(self, model_name: str = 'all-MiniLM-L6-v2'):
        self.model_name = model_name
        self._model = None
    
    def _load_model(self):
        """Lazy load the model."""
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                print(f"⏳ Loading embedding model {self.model_name}...")
                self._model = SentenceTransformer(self.model_name)
                print(f"✅ Embedding model loaded")
            except ImportError:
                raise ImportError(
                    "sentence-transformers not installed. "
                    "Run: pip install sentence-transformers"
                )
    
    def embed(self, text: str) -> List[float]:
        """
        Generate embedding for a text.
        
        Returns:
            List of floats representing the embedding vector.
        """
        self._load_model()
        return self._model.encode(text).tolist()
    
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts.
        
        Returns:
            List of embedding vectors.
        """
        self._load_model()
        return self._model.encode(texts).tolist()

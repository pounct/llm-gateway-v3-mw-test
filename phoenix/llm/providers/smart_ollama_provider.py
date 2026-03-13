"""
Phoenix LLM Gateway - Smart Ollama Provider
Version: 1.1.0 (Stabilized)

FIXES APPLIED:
- Model-Level Health Check integration
- Timeout configuration from config
- Proper error handling with model tracker updates
- Best-match cache retrieval
"""

import asyncio
import time
import httpx
from typing import List, Dict, Any, Optional, Tuple
from .base_provider import BaseLLMProvider
from ..strategy.scoring_engine import ScoringEngine
from ..monitoring.server_monitor import ServerMonitor
from ..monitoring.model_availability import ModelAvailabilityTracker
from ..strategy.retry_manager import RetryManager
from ..caching.semantic_cache import SemanticCache
from ..embeddings.local_embedder import LocalEmbedder


class SmartOllamaProvider(BaseLLMProvider):
    """
    Smart Ollama provider with model-level health checking.
    
    Key improvements:
    - Checks model availability BEFORE attempting call
    - Uses cache with TTL and best-match
    - Updates health tracker on success/failure
    - Configurable timeouts
    """
    
    def __init__(
        self,
        servers_data: List[Dict],
        timeout_seconds: float = 20.0,
        cache_ttl_hours: int = 24
    ):
        self.servers_data = servers_data
        self.timeout_seconds = timeout_seconds
        
        # Components
        self.monitor = ServerMonitor()
        self.scorer = ScoringEngine()
        self.cache = SemanticCache(ttl_hours=cache_ttl_hours)
        self.embedder = LocalEmbedder()
        
        # Model availability tracker (injected from ProviderPool)
        self._model_tracker: Optional[ModelAvailabilityTracker] = None
    
    def set_model_tracker(self, tracker: ModelAvailabilityTracker):
        """Inject the model availability tracker."""
        self._model_tracker = tracker
    
    # =========================================================================
    # MAIN INTERFACE
    # =========================================================================
    
    async def generate(self, prompt: str, model: str) -> Dict[str, Any]:
        """
        Generate text with smart server selection.
        
        Flow:
        1. Check cache (best-match)
        2. Filter servers by model availability
        3. Score and rank servers
        4. Execute with fallback
        5. Update cache and health tracker
        """
        start_time = time.time()
        
        # Run sync logic in thread pool
        response_text, is_cached, server_used = await asyncio.to_thread(
            self._sync_generate_logic,
            prompt,
            model
        )
        
        latency_ms = (time.time() - start_time) * 1000
        
        return {
            "response": response_text,
            "latency_ms": round(latency_ms, 2),
            "provider": "ollama",
            "model": model,
            "cached": is_cached,
            "server_used": server_used
        }
    
    def _sync_generate_logic(
        self,
        prompt: str,
        model: str
    ) -> Tuple[str, bool, Optional[str]]:
        """
        Internal sync logic for generation.
        
        Returns:
            Tuple of (response, is_cached, server_used)
        """
        # =============================================
        # STEP 1: CACHE CHECK (with model filter)
        # =============================================
        print(f"🔍 Checking cache for model: {model}")
        prompt_embedding = self.embedder.embed(prompt)
        
        # Use best-match retrieval with model filter
        cached_response = self.cache.get(
            query_embedding=prompt_embedding,
            model=model
        )
        
        if cached_response:
            return cached_response, True, None
        
        # =============================================
        # STEP 2: FILTER SERVERS BY MODEL AVAILABILITY
        # =============================================
        viable_servers = self._get_viable_servers(model)
        
        if not viable_servers:
            error_msg = f"No servers have model '{model}' available"
            print(f"🚨 {error_msg}")
            return error_msg, False, None
        
        print(f"📊 Found {len(viable_servers)} servers with model '{model}'")
        
        # =============================================
        # STEP 3: SCORE AND RANK SERVERS
        # =============================================
        scored_servers = []
        
        for server in viable_servers:
            real_metrics = self.monitor.get_realtime_metrics(server['id'])
            
            # Circuit breaker: skip servers with low success rate
            if real_metrics['success_rate'] < 0.2 and real_metrics['total_requests'] > 10:
                print(f"   ⚠️ Skipping server {server['id']} (low success rate)")
                continue
            
            full_metrics = {
                'tokens_per_second': server.get('perf_tokens_per_second', 10),
                'latency': real_metrics['avg_latency'],
                'success_rate': real_metrics['success_rate']
            }
            
            score = self.scorer.calculate_score(full_metrics)
            server_copy = server.copy()
            server_copy['dynamic_score'] = score
            scored_servers.append(server_copy)
        
        # Sort by score
        sorted_servers = sorted(
            scored_servers,
            key=lambda x: x['dynamic_score'],
            reverse=True
        )
        
        if not sorted_servers:
            return "Error: No healthy servers available.", False, None
        
        # =============================================
        # STEP 4: EXECUTE WITH FALLBACK
        # =============================================
        try:
            result = RetryManager.execute_with_fallback(
                sorted_servers=sorted_servers,
                call_logic=lambda srv: self._safe_call(srv, prompt, model),
                max_retries=3
            )
            
            # Success!
            response_text = result.get("text", "")
            server_id = result.get("server_id")
            
            # Record success
            if self._model_tracker and server_id:
                self._model_tracker.record_model_success(server_id, model)
            
            # Update cache
            self.cache.set(prompt_embedding, response_text, model)
            
            return response_text, False, server_id
            
        except ConnectionError as e:
            return str(e), False, None
    
    def _get_viable_servers(self, model: str) -> List[Dict]:
        """
        Get servers that have the requested model.
        
        Uses ModelAvailabilityTracker if available, otherwise falls back
        to all servers.
        """
        if self._model_tracker:
            # Get server IDs that have this model
            available_server_ids = self._model_tracker.get_servers_for_model(
                model,
                healthy_only=True
            )
            
            # Filter servers_data
            return [
                s for s in self.servers_data
                if s.get('id') in available_server_ids
            ]
        
        # Fallback: assume all servers have all models
        return self.servers_data
    
    def _safe_call(
        self,
        server: Dict,
        prompt: str,
        model: str
    ) -> Dict[str, Any]:
        """
        Make a safe HTTP call to an Ollama server.
        
        Returns dict with 'text', 'usage', and 'server_id'.
        Updates health tracker on failure.
        """
        target_url = server['ip_port']
        server_id = server.get('id', 'unknown')
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False
        }
        
        start_time = time.time()
        
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    f"{target_url}/api/generate",
                    json=payload
                )
                response.raise_for_status()
                
                duration = time.time() - start_time
                
                # Record success in monitor
                self.monitor.record_call(server_id, duration, success=True)
                
                # Parse response
                json_resp = response.json()
                
                # Extract tokens
                input_tokens = json_resp.get("prompt_eval_count", 0)
                output_tokens = json_resp.get("eval_count", 0)
                
                return {
                    "text": json_resp.get("response", ""),
                    "usage": {
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens
                    },
                    "server_id": server_id
                }
                
        except httpx.TimeoutException as e:
            duration = time.time() - start_time
            self.monitor.record_call(server_id, duration, success=False)
            
            # Update model tracker
            if self._model_tracker:
                self._model_tracker.record_model_failure(server_id, model)
            
            raise Exception(f"Timeout on server {server_id}")
            
        except httpx.HTTPStatusError as e:
            duration = time.time() - start_time
            self.monitor.record_call(server_id, duration, success=False)
            
            # Check for "model not found" error
            if e.response.status_code == 404:
                if self._model_tracker:
                    self._model_tracker.record_model_failure(server_id, model)
                raise Exception(f"Model '{model}' not found on server {server_id}")
            
            raise Exception(f"HTTP {e.response.status_code} on server {server_id}")
            
        except Exception as e:
            duration = time.time() - start_time
            self.monitor.record_call(server_id, duration, success=False)
            
            # Update model tracker
            if self._model_tracker:
                self._model_tracker.record_model_failure(server_id, model)
            
            raise e
    
    # =========================================================================
    # STREAMING (Not implemented - returns iterator with error message)
    # =========================================================================
    
    def stream(self, prompt: str, model: str = None):
        """Streaming not yet implemented."""
        yield "Streaming not implemented for SmartOllamaProvider"
    
    def health_check(self) -> bool:
        """Check if provider is healthy."""
        # Check if we have any servers with any models
        if self._model_tracker:
            stats = self._model_tracker.get_stats()
            return stats.get("healthy_servers", 0) > 0
        
        # Fallback: check if we have server data
        return len(self.servers_data) > 0

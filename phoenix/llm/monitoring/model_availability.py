"""
Phoenix LLM Gateway - Model Availability Tracker
Version: 1.1.0 (Stabilized)

FEATURES:
- Startup API Scan: Query /api/tags on each Ollama server
- Periodic Cache Refresh: Refresh model list every N minutes
- Failure-based Invalidation: Mark models unavailable on failure
- Thread-safe with asyncio
"""

import asyncio
import httpx
import time
from typing import Dict, List, Set, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
import os


@dataclass
class ServerModels:
    """Tracks model availability for a single server."""
    
    server_id: str
    server_url: str
    models: Set[str] = field(default_factory=set)
    last_checked: float = 0.0
    is_healthy: bool = True
    check_failures: int = 0
    
    def has_model(self, model_name: str) -> bool:
        """Check if a specific model is available."""
        # Normalize model name (remove :latest suffix)
        normalized = model_name.replace(":latest", "")
        
        # Check exact match or partial match
        for available in self.models:
            if normalized in available or available in normalized:
                return True
        return False
    
    def mark_failure(self, model_name: str):
        """Mark a model as potentially unavailable after failure."""
        self.check_failures += 1
        # After 3 consecutive failures, consider server unhealthy
        if self.check_failures >= 3:
            self.is_healthy = False
    
    def mark_success(self):
        """Reset failure count on success."""
        self.check_failures = 0
        self.is_healthy = True


@dataclass
class ModelLocation:
    """Tracks where a model is available."""
    
    model_name: str
    server_ids: Set[str] = field(default_factory=set)
    last_updated: float = 0.0


class ModelAvailabilityTracker:
    """
    Tracks model availability across all Ollama servers.
    
    HYBRID APPROACH:
    1. Startup Scan: Query all servers at startup
    2. Periodic Refresh: Update model list every N minutes
    3. Failure-based Invalidation: Mark unavailable on repeated failures
    
    Thread-safe for multi-worker use.
    """
    
    def __init__(
        self,
        refresh_interval_minutes: int = 10,
        max_failures_before_unavailable: int = 3,
        request_timeout_seconds: float = 5.0,
        storage_path: str = "phoenix/runtime/model_availability.json"
    ):
        self.refresh_interval = refresh_interval_minutes * 60  # Convert to seconds
        self.max_failures = max_failures_before_unavailable
        self.timeout = request_timeout_seconds
        self.storage_path = storage_path
        
        # Server ID -> ServerModels
        self._servers: Dict[str, ServerModels] = {}
        
        # Model name -> ModelLocation (reverse index)
        self._model_index: Dict[str, ModelLocation] = {}
        
        # Background refresh task
        self._refresh_task: Optional[asyncio.Task] = None
        self._running = False
        
        # Last full refresh
        self._last_refresh: float = 0.0
    
    # =========================================================================
    # INITIALIZATION
    # =========================================================================
    
    async def initialize(self, servers_data: List[Dict[str, Any]]) -> int:
        """
        Initialize tracker with server data.
        
        Performs initial scan of all servers.
        
        Args:
            servers_data: List of server configs with 'id' and 'ip_port'
            
        Returns:
            Number of servers successfully scanned
        """
        # Register all servers
        for server in servers_data:
            server_id = server.get('id')
            server_url = server.get('ip_port')
            
            if server_id and server_url:
                self._servers[server_id] = ServerModels(
                    server_id=server_id,
                    server_url=server_url
                )
        
        print(f"📊 Model Availability Tracker: {len(self._servers)} servers registered")
        
        # Perform initial scan
        success_count = await self._scan_all_servers()
        
        # Start background refresh
        self._running = True
        self._refresh_task = asyncio.create_task(self._periodic_refresh())
        
        return success_count
    
    async def shutdown(self):
        """Stop background refresh and save state."""
        self._running = False
        
        if self._refresh_task:
            self._refresh_task.cancel()
            try:
                await self._refresh_task
            except asyncio.CancelledError:
                pass
        
        self._save_state()
        print("🛑 Model Availability Tracker stopped")
    
    # =========================================================================
    # PUBLIC API
    # =========================================================================
    
    def is_model_available(self, model_name: str, server_id: Optional[str] = None) -> bool:
        """
        Check if a model is available.
        
        Args:
            model_name: Model to check
            server_id: If provided, check only this server. Otherwise check all.
            
        Returns:
            True if model is available on at least one server
        """
        normalized = self._normalize_model_name(model_name)
        
        if server_id:
            # Check specific server
            server = self._servers.get(server_id)
            if server and server.is_healthy:
                return server.has_model(normalized)
            return False
        
        # Check all servers
        for server in self._servers.values():
            if server.is_healthy and server.has_model(normalized):
                return True
        
        return False
    
    def get_servers_for_model(self, model_name: str, healthy_only: bool = True) -> List[str]:
        """
        Get all servers that have a specific model.
        
        Args:
            model_name: Model to find
            healthy_only: Only return healthy servers
            
        Returns:
            List of server IDs that have the model
        """
        normalized = self._normalize_model_name(model_name)
        servers = []
        
        for server_id, server in self._servers.items():
            if healthy_only and not server.is_healthy:
                continue
            
            if server.has_model(normalized):
                servers.append(server_id)
        
        return servers
    
    def get_available_models(self, server_id: Optional[str] = None) -> Set[str]:
        """
        Get all available models.
        
        Args:
            server_id: If provided, get models for this server only
            
        Returns:
            Set of available model names
        """
        if server_id:
            server = self._servers.get(server_id)
            return server.models if server else set()
        
        # Return all models from all servers
        all_models = set()
        for server in self._servers.values():
            if server.is_healthy:
                all_models.update(server.models)
        return all_models
    
    def record_model_failure(self, server_id: str, model_name: str):
        """
        Record that a model call failed on a server.
        
        After max_failures, the server is marked unhealthy.
        
        Args:
            server_id: Server that failed
            model_name: Model that was attempted
        """
        server = self._servers.get(server_id)
        if server:
            server.mark_failure(model_name)
            print(f"⚠️ Model failure recorded: {model_name} on {server_id} (failures: {server.check_failures})")
            
            if not server.is_healthy:
                print(f"🔴 Server {server_id} marked unhealthy due to repeated failures")
    
    def record_model_success(self, server_id: str, model_name: str):
        """
        Record that a model call succeeded.
        
        Resets failure count for the server.
        
        Args:
            server_id: Server that succeeded
            model_name: Model that was called
        """
        server = self._servers.get(server_id)
        if server:
            server.mark_success()
    
    def get_stats(self) -> Dict[str, Any]:
        """Get statistics about model availability."""
        healthy_count = sum(1 for s in self._servers.values() if s.is_healthy)
        total_models = len(self.get_available_models())
        
        return {
            "total_servers": len(self._servers),
            "healthy_servers": healthy_count,
            "unhealthy_servers": len(self._servers) - healthy_count,
            "total_models": total_models,
            "last_refresh": datetime.fromtimestamp(self._last_refresh).isoformat() if self._last_refresh else None,
            "refresh_interval_minutes": self.refresh_interval / 60
        }
    
    # =========================================================================
    # SERVER SCANNING
    # =========================================================================
    
    async def _scan_all_servers(self) -> int:
        """
        Scan all servers for their available models.
        
        Returns:
            Number of servers successfully scanned
        """
        print("🔍 Scanning servers for available models...")
        
        tasks = [
            self._scan_server(server_id, server.server_url)
            for server_id, server in self._servers.items()
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        success_count = sum(1 for r in results if r is True)
        self._last_refresh = time.time()
        
        # Rebuild model index
        self._rebuild_model_index()
        
        # Save state
        self._save_state()
        
        print(f"✅ Scanned {success_count}/{len(self._servers)} servers")
        print(f"📋 Found {len(self._model_index)} unique models")
        
        return success_count
    
    async def _scan_server(self, server_id: str, server_url: str) -> bool:
        """
        Scan a single server for its models using /api/tags.
        
        Returns:
            True if scan succeeded
        """
        server = self._servers.get(server_id)
        if not server:
            return False
        
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(f"{server_url}/api/tags")
                
                if response.status_code == 200:
                    data = response.json()
                    models = data.get("models", [])
                    
                    # Extract model names
                    model_names = {m.get("name", "") for m in models if m.get("name")}
                    
                    # Update server
                    server.models = model_names
                    server.last_checked = time.time()
                    server.is_healthy = True
                    server.check_failures = 0
                    
                    print(f"   ✓ {server_id}: {len(model_names)} models")
                    return True
                else:
                    print(f"   ✗ {server_id}: HTTP {response.status_code}")
                    server.check_failures += 1
                    return False
                    
        except Exception as e:
            print(f"   ✗ {server_id}: {e}")
            server.check_failures += 1
            return False
    
    async def _periodic_refresh(self):
        """Background task to periodically refresh model lists."""
        while self._running:
            try:
                await asyncio.sleep(self.refresh_interval)
                
                if self._running:
                    print("🔄 Periodic model availability refresh...")
                    await self._scan_all_servers()
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"⚠️ Error in periodic refresh: {e}")
    
    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================
    
    def _normalize_model_name(self, model_name: str) -> str:
        """Normalize model name for comparison."""
        # Remove :latest suffix
        return model_name.replace(":latest", "").lower()
    
    def _rebuild_model_index(self):
        """Rebuild the reverse index of models to servers."""
        self._model_index.clear()
        
        for server_id, server in self._servers.items():
            for model in server.models:
                normalized = self._normalize_model_name(model)
                
                if normalized not in self._model_index:
                    self._model_index[normalized] = ModelLocation(model_name=normalized)
                
                self._model_index[normalized].server_ids.add(server_id)
                self._model_index[normalized].last_updated = time.time()
    
    def _save_state(self):
        """Persist current state to disk."""
        try:
            os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)
            
            data = {
                "last_refresh": self._last_refresh,
                "servers": {
                    server_id: {
                        "models": list(server.models),
                        "is_healthy": server.is_healthy,
                        "last_checked": server.last_checked,
                        "check_failures": server.check_failures
                    }
                    for server_id, server in self._servers.items()
                }
            }
            
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
                
        except Exception as e:
            print(f"⚠️ Error saving model availability state: {e}")
    
    def _load_state(self) -> bool:
        """Load persisted state from disk."""
        if not os.path.exists(self.storage_path):
            return False
        
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            self._last_refresh = data.get("last_refresh", 0)
            
            for server_id, server_data in data.get("servers", {}).items():
                if server_id in self._servers:
                    server = self._servers[server_id]
                    server.models = set(server_data.get("models", []))
                    server.is_healthy = server_data.get("is_healthy", True)
                    server.last_checked = server_data.get("last_checked", 0)
                    server.check_failures = server_data.get("check_failures", 0)
            
            self._rebuild_model_index()
            return True
            
        except Exception as e:
            print(f"⚠️ Error loading model availability state: {e}")
            return False

"""
Phoenix LLM Gateway - Server Monitor
Version: 1.1.0
"""

import json
import os
from collections import defaultdict
from typing import Dict, Any


class ServerMonitor:
    """
    Monitor avec persistance disque.
    Tracks latency, success rate, and request count per server.
    """

    def __init__(
        self,
        storage_path: str = "phoenix/runtime/server_stats.json",
        smoothing_factor: float = 0.2
    ):
        self.alpha = smoothing_factor  # EMA smoothing
        self.storage_path = storage_path

        self.history: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            'avg_latency': 5.0,
            'success_rate': 0.5,
            'total_requests': 0
        })

        self._load()

    def record_call(self, server_id: str, duration: float, success: bool):
        """
        Record a call result.
        
        Uses Exponential Moving Average for smooth updates.
        """
        stats = self.history[server_id]

        # EMA for latency
        stats['avg_latency'] = (
            stats['avg_latency'] * (1 - self.alpha)
        ) + (duration * self.alpha)

        # EMA for success rate
        current_success = 1.0 if success else 0.0
        stats['success_rate'] = (
            stats['success_rate'] * (1 - self.alpha)
        ) + (current_success * self.alpha)

        stats['total_requests'] += 1

        self._save()

    def get_realtime_metrics(self, server_id: str) -> Dict[str, Any]:
        """Get current metrics for a server."""
        return self.history[server_id]

    def get_performance_score(self, server_id: str) -> float:
        """Get performance score (inverse of latency)."""
        stats = self.history[server_id]
        latency = stats['avg_latency']
        # Normalize: 0s = score 1, 5s = score 0
        return max(0, 1 - (latency / 5.0))

    def get_reliability_score(self, server_id: str) -> float:
        """Get reliability score (success rate)."""
        return self.history[server_id]['success_rate']

    def is_healthy(self, server_id: str, threshold: float = 0.2) -> bool:
        """Check if server is healthy."""
        stats = self.history[server_id]
        # Consider healthy if success rate > threshold
        # and has been tested (total_requests > 0)
        if stats['total_requests'] == 0:
            return True  # Unknown, assume healthy
        return stats['success_rate'] > threshold

    def _load(self):
        """Load persisted stats."""
        if os.path.exists(self.storage_path):
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for server_id, stats in data.items():
                        self.history[server_id] = stats
                print("📂 Server stats loaded")
            except Exception as e:
                print(f"⚠️ Error loading server stats: {e}")

    def _save(self):
        """Persist stats to disk."""
        try:
            os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(dict(self.history), f, indent=2)
        except Exception as e:
            print(f"⚠️ Error saving server stats: {e}")

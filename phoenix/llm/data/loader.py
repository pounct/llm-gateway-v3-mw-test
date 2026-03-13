"""
Phoenix LLM Gateway - Server Data Loader
Version: 1.1.0

Loads server configurations from JSON files.
"""

import json
import os
from typing import List, Dict, Any
from pathlib import Path


def load_all_servers(data_path: str) -> List[Dict[str, Any]]:
    """
    Load all server configurations from JSON files in a directory.
    
    Args:
        data_path: Path to directory containing JSON files
        
    Returns:
        List of server configuration dicts
    """
    servers = []
    
    if not os.path.exists(data_path):
        print(f"⚠️ Data path does not exist: {data_path}")
        return servers
    
    # Find all JSON files
    data_dir = Path(data_path)
    json_files = list(data_dir.glob("*.json"))
    
    if not json_files:
        print(f"⚠️ No JSON files found in: {data_path}")
        return servers
    
    for json_file in json_files:
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # Handle different JSON structures
            if isinstance(data, list):
                servers.extend(data)
            elif isinstance(data, dict):
                # Could be a single server or a dict with servers key
                if "servers" in data:
                    servers.extend(data["servers"])
                else:
                    servers.append(data)
                    
        except Exception as e:
            print(f"⚠️ Error loading {json_file}: {e}")
    
    print(f"📂 Loaded {len(servers)} server configurations from {len(json_files)} files")
    return servers


def get_available_models(servers: List[Dict[str, Any]]) -> List[str]:
    """
    Extract unique model names from server configs.
    
    Args:
        servers: List of server configurations
        
    Returns:
        List of unique model names
    """
    models = set()
    
    for server in servers:
        model = server.get("model")
        if model:
            models.add(model)
    
    return list(models)


def filter_servers_by_model(
    servers: List[Dict[str, Any]],
    model_name: str
) -> List[Dict[str, Any]]:
    """
    Filter servers that have a specific model.
    
    Args:
        servers: List of server configurations
        model_name: Model to filter by
        
    Returns:
        Filtered list of servers
    """
    normalized = model_name.replace(":latest", "").lower()
    
    return [
        s for s in servers
        if normalized in s.get("model", "").lower()
    ]

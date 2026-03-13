"""
Phoenix LLM Gateway - Retry Manager
Version: 1.1.0
"""

import time
from typing import List, Dict, Callable, Any


class RetryManager:
    """
    Gère les tentatives d'appel avec basculement automatique
    sur les serveurs suivants dans la liste triée.
    """

    @staticmethod
    def execute_with_fallback(
        sorted_servers: List[Dict],
        call_logic: Callable[[Dict], Any],
        max_retries: int = 3
    ) -> Dict[str, Any]:
        """
        Tente d'exécuter la logique d'appel sur les meilleurs serveurs.
        
        Args:
            sorted_servers: Liste de serveurs TRIÉS par score (meilleur en premier).
            call_logic: Fonction qui prend un serveur en argument et retourne la réponse.
            max_retries: Nombre maximum de serveurs différents à essayer.
            
        Returns:
            Dict avec 'text', 'usage', 'server_id'
            
        Raises:
            ConnectionError: Si tous les serveurs ont échoué.
        """
        
        attempts = 0
        last_error = None
        
        for server in sorted_servers:
            if attempts >= max_retries:
                break
            
            server_id = server.get('id', 'unknown')
            
            try:
                print(f"🔄 Tentative {attempts + 1} sur serveur {server_id}...")
                
                response = call_logic(server)
                
                print(f"✅ Succès sur serveur {server_id}")
                return response

            except Exception as e:
                last_error = e
                print(f"❌ Échec serveur {server_id} : {e}")
                attempts += 1
        
        raise ConnectionError(
            f"🚨 Tous les serveurs ont échoué. Dernière erreur: {last_error}"
        )

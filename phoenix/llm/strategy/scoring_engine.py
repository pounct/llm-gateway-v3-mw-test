"""
Phoenix LLM Gateway - Scoring Engine
Version: 1.1.0
"""


class ScoringEngine:
    """
    Moteur de scoring mathématique pour évaluer la pertinence d'un serveur.
    """

    @staticmethod
    def calculate_score(server_metrics: dict, weights: dict = None) -> float:
        """
        Calcule un score normalisé entre 0 et 100.
        
        server_metrics: {
            'tokens_per_second': float,
            'latency': float (secondes),
            'success_rate': float (0.0 à 1.0)
        }
        """
        
        # Pondération par défaut
        w = weights or {
            'speed': 0.5,      # On privilégie la vitesse
            'latency': 0.3,    # La réactivité
            'reliability': 0.2 # La confiance
        }

        # Extraction et sécurisation des données
        tps = float(server_metrics.get('tokens_per_second', 0))
        latency = float(server_metrics.get('latency', 999))
        success = float(server_metrics.get('success_rate', 0.5))

        # Normalisation
        norm_speed = min(tps / 100.0, 1.0)  # Max 100 tps
        norm_latency = max(0, 1 - (latency / 5.0))  # 0-5s range
        # Fiabilité est déjà entre 0 et 1

        # Calcul du score final
        score = (
            (norm_speed * w['speed']) +
            (norm_latency * w['latency']) +
            (success * w['reliability'])
        ) * 100

        return round(score, 2)

"""Historique des workflows en mémoire (id → workflow)."""
import itertools
import threading

from .models import Workflow

WORKFLOWS: dict[str, Workflow] = {}

# Interventions ouvertes : patient → (id du workflow, type d'intervention, heure d'ouverture)
INTERVENTIONS: dict[str, tuple[str, str, float]] = {}

_compteur = itertools.count(1)
_verrou = threading.Lock()  # le thread d'écoute gRPC et l'API peuvent créer un workflow en même temps


def nouvel_id() -> str:
    with _verrou:
        return f"WF-{next(_compteur):04d}"


def reinitialiser() -> None:
    """Vide l'historique (utilisé par les tests)."""
    WORKFLOWS.clear()
    INTERVENTIONS.clear()

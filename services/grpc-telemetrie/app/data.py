"""Données en mémoire de la télémétrie (remplaçables par une base de séries temporelles)."""
import threading
from collections import defaultdict, deque

# Un seul verrou : le serveur gRPC traite les appels dans plusieurs threads en même temps
VERROU = threading.Lock()

# Les 100 dernières mesures de chaque patient (les plus anciennes sont oubliées)
MESURES: dict[str, deque] = defaultdict(lambda: deque(maxlen=100))

# Les 200 dernières alertes, tous patients confondus
ALERTES: deque = deque(maxlen=200)

# (patient, type, niveau) → horodatage de la dernière alerte, pour éviter les répétitions
DERNIERE_ALERTE: dict[tuple, int] = {}


def reinitialiser() -> None:
    """Remet les données à zéro (utilisé par les tests)."""
    with VERROU:
        MESURES.clear()
        ALERTES.clear()
        DERNIERE_ALERTE.clear()

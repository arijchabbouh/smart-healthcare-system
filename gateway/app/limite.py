"""Limite de connexion : 5 échecs en 5 minutes pour un identifiant → bloqué 5 minutes.

En mémoire (une seule gateway) ; avec plusieurs gateways il faudrait un stockage partagé.
"""
import math
import threading
import time

ECHECS_MAX = 5
FENETRE_S = 300
BLOCAGE_S = 300

_essais: dict[str, list[float]] = {}   # identifiant → heures des essais ratés ou en cours
_bloques: dict[str, float] = {}        # identifiant → heure de fin du blocage
_verrou = threading.Lock()


def _nettoyer(maintenant: float) -> None:
    """Oublie les entrées périmées (sinon des identifiants inventés rempliraient la mémoire)."""
    for nom in [n for n, fin in _bloques.items() if fin <= maintenant]:
        del _bloques[nom]
        _essais.pop(nom, None)
    for nom in [n for n, h in _essais.items() if h[-1] <= maintenant - FENETRE_S]:
        del _essais[nom]


def commencer(nom: str) -> int:
    """À appeler avant de vérifier le mot de passe. Renvoie 0, ou le nombre de secondes d'attente.

    L'essai est compté tout de suite comme un échec : des requêtes envoyées en même temps
    ne peuvent pas dépasser la limite. reussir() l'efface si le mot de passe est bon.
    """
    with _verrou:
        maintenant = time.monotonic()
        _nettoyer(maintenant)
        if nom in _bloques:
            return max(1, math.ceil(_bloques[nom] - maintenant))  # entre 1 et 300 s
        recents = [h for h in _essais.get(nom, []) if h > maintenant - FENETRE_S]
        _essais[nom] = recents + [maintenant]
        if len(_essais[nom]) >= ECHECS_MAX:
            _bloques[nom] = maintenant + BLOCAGE_S
        return 0


def reussir(nom: str) -> None:
    with _verrou:
        _essais.pop(nom, None)
        _bloques.pop(nom, None)


def reinitialiser() -> None:
    """Utilisé par les tests."""
    with _verrou:
        _essais.clear()
        _bloques.clear()

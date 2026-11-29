"""Secrets lus dans l'environnement (fichier .env). Aucune valeur par défaut : on refuse de démarrer."""
import os


def secret_obligatoire(nom: str) -> str:
    valeur = os.getenv(nom, "").strip()
    if not valeur:
        raise RuntimeError(f"{nom} manquant : le définir dans .env (voir .env.example)")
    return valeur

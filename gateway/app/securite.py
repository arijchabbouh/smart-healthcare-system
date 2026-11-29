"""Authentification JWT et contrôle d'accès par rôle."""
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import secret_obligatoire
from .data import UTILISATEURS

JWT_SECRET = secret_obligatoire("JWT_SECRET")
ALGORITHME = "HS256"
DUREE = timedelta(hours=2)
BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))  # 4 dans les tests seulement


def hacher(mot_de_passe: str) -> str:
    return bcrypt.hashpw(mot_de_passe.encode(), bcrypt.gensalt(BCRYPT_ROUNDS)).decode()


# Vérifié quand l'identifiant n'existe pas : même temps de réponse, on ne devine pas les comptes
HACHAGE_FACTICE = hacher("compte inexistant")

# auto_error=False : on renvoie nous-mêmes 401 (et non 403) quand le jeton manque
_bearer = HTTPBearer(auto_error=False)


def authentifier(nom: str, mot_de_passe: str) -> Optional[dict]:
    compte = UTILISATEURS.get(nom)
    secret = mot_de_passe.encode()
    if len(secret) > 72 or b"\0" in secret:  # limites de bcrypt
        return None
    hachage = compte["hachage"] if compte else HACHAGE_FACTICE
    correct = bcrypt.checkpw(secret, hachage.encode())
    return compte if correct else None


def creer_jeton(nom: str, compte: dict) -> str:
    maintenant = datetime.now(timezone.utc)
    contenu = {"sub": nom, "role": compte["role"], "patient_id": compte["patient_id"],
               "iat": maintenant, "exp": maintenant + DUREE}  # émis le / expire le
    return jwt.encode(contenu, JWT_SECRET, algorithm=ALGORITHME)


def utilisateur_courant(request: Request,
                        credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> dict:
    """Dépendance FastAPI : lit « Authorization: Bearer <jeton> » et renvoie son contenu."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Jeton manquant",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        # vérifie la signature ET la date d'expiration ; l'algorithme est imposé
        utilisateur = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[ALGORITHME])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Jeton invalide ou expiré",
                            headers={"WWW-Authenticate": "Bearer"})
    request.state.utilisateur = utilisateur  # pour le journal d'accès, même si le rôle est refusé
    return utilisateur


def exiger_roles(*roles: str):
    """Fabrique une dépendance qui laisse passer seulement les rôles donnés (sinon 403)."""
    def verifier(utilisateur: dict = Depends(utilisateur_courant)) -> dict:
        if utilisateur["role"] not in roles:
            raise HTTPException(status_code=403, detail=f"Accès refusé au rôle {utilisateur['role']}")
        return utilisateur
    return verifier


personnel_soignant = exiger_roles("MEDECIN")  # données médicales : jamais l'admin
administrateur = exiger_roles("ADMIN")        # statistiques anonymes

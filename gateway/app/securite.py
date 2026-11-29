"""Authentification JWT et contrôle d'accès par rôle."""
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .data import UTILISATEURS, empreinte

JWT_SECRET = os.getenv("JWT_SECRET", "change-moi-en-production")
ALGORITHME = "HS256"
DUREE = timedelta(hours=2)

# auto_error=False : on renvoie nous-mêmes 401 (et non 403) quand le jeton manque
_bearer = HTTPBearer(auto_error=False)


def authentifier(nom: str, mot_de_passe: str) -> Optional[dict]:
    compte = UTILISATEURS.get(nom)
    # compare_digest : comparaison en temps constant (pas d'indice pour un attaquant)
    if compte and hmac.compare_digest(compte["empreinte"], empreinte(mot_de_passe)):
        return compte
    return None


def creer_jeton(nom: str, compte: dict) -> str:
    maintenant = datetime.now(timezone.utc)
    contenu = {"sub": nom, "role": compte["role"], "patient_id": compte["patient_id"],
               "iat": maintenant, "exp": maintenant + DUREE}  # émis le / expire le
    return jwt.encode(contenu, JWT_SECRET, algorithm=ALGORITHME)


def utilisateur_courant(credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> dict:
    """Dépendance FastAPI : lit « Authorization: Bearer <jeton> » et renvoie son contenu."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Jeton manquant",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        # vérifie la signature ET la date d'expiration ; l'algorithme est imposé
        return jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[ALGORITHME])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Jeton invalide ou expiré",
                            headers={"WWW-Authenticate": "Bearer"})


def exiger_roles(*roles: str):
    """Fabrique une dépendance qui laisse passer seulement les rôles donnés (sinon 403)."""
    def verifier(utilisateur: dict = Depends(utilisateur_courant)) -> dict:
        if utilisateur["role"] not in roles:
            raise HTTPException(status_code=403, detail=f"Accès refusé au rôle {utilisateur['role']}")
        return utilisateur
    return verifier


personnel_soignant = exiger_roles("MEDECIN")  # données médicales : jamais l'admin
administrateur = exiger_roles("ADMIN")        # statistiques anonymes

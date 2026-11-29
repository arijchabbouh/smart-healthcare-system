"""Règles métier CNAM, indépendantes de SOAP (donc faciles à tester)."""
import hashlib
import hmac
import os
from datetime import date
from decimal import Decimal
from typing import Optional

from . import data

SECRET_SIGNATURE = os.getenv("CNAM_SECRET", "secret-demo-cnam").encode()


def droits_ouverts(assure: dict, jour: Optional[date] = None) -> bool:
    return (jour or date.today()) <= assure["fin_droits"]


def taux_acte(assure: dict, filiere: Optional[str] = None) -> int:
    """APCI → 100 %, sinon le taux de la filière."""
    if assure["apci"]:
        return data.TAUX_APCI
    return data.FILIERES[filiere or assure["filiere"]]["taux"]


def prix_acte(lettre_cle: str, coefficient: int) -> Decimal:
    return data.LETTRES_CLES[lettre_cle][1] * coefficient


def plafond_restant(assure: dict, filiere: str) -> Optional[Decimal]:
    plafond = data.FILIERES[filiere]["plafond"]
    if plafond is None or assure["apci"]:
        return None  # pas de plafond
    return max(plafond - assure["consomme"], Decimal("0"))


def remboursement(montant: Decimal, taux: int, plafond: Optional[Decimal]) -> Decimal:
    rembourse = (montant * taux / 100).quantize(Decimal("0.001"))
    return rembourse if plafond is None else min(rembourse, plafond)


def signer(*elements: object) -> str:
    """Signature HMAC-SHA256 : prouve que la feuille vient de la CNAM et n'a pas été modifiée."""
    contenu = "|".join(str(e) for e in elements).encode()
    return hmac.new(SECRET_SIGNATURE, contenu, hashlib.sha256).hexdigest()

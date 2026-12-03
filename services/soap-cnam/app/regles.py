"""Règles métier CNAM, indépendantes de SOAP (donc faciles à tester)."""
import hashlib
import hmac
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from . import data
from .config import secret_obligatoire

SECRET_SIGNATURE = secret_obligatoire("CNAM_SECRET").encode()


def droits_ouverts(assure: dict, jour: Optional[date] = None) -> bool:
    return (jour or date.today()) <= assure["fin_droits"]


def taux_acte(assure: dict, lettre_cle: str, lie_apci: bool = False) -> int:
    """100 % si l'acte soigne l'APCI reconnue, sinon le taux de sa lettre-clé (70, 75 ou 80 %)."""
    if assure["apci"] and lie_apci:
        return data.TAUX_APCI
    return data.LETTRES_CLES[lettre_cle][2]


def taux_medicament(assure: dict, code_vignette: str) -> int:
    """100 % si le médicament traite l'APCI du patient, sinon le taux de sa catégorie."""
    if code_vignette in data.MEDICAMENTS_APCI.get(assure["apci"], set()):
        return data.TAUX_APCI
    return data.TAUX_MEDICAMENTS[data.VIGNETTES[code_vignette][2]]


def prix_acte(lettre_cle: str, coefficient: int) -> Decimal:
    return data.LETTRES_CLES[lettre_cle][1] * coefficient


def plafond_annuel(assure: dict, filiere: str) -> Optional[Decimal]:
    """None : pas de plafond (filière publique). Sinon 450 DT + 225 DT par personne à charge (max 4)."""
    if not data.FILIERES[filiere]["plafond"]:
        return None
    personnes = min(assure["personnes_a_charge"], data.PERSONNES_A_CHARGE_MAX)
    return data.PLAFOND_ASSURE + data.PLAFOND_PAR_PERSONNE * personnes


def plafond_restant(assure: dict, filiere: str) -> Optional[Decimal]:
    """Les soins APCI sont exclus du plafond par l'appelant."""
    plafond = plafond_annuel(assure, filiere)
    return None if plafond is None else max(plafond - assure["consomme"], Decimal("0"))


def accord_requis(lettre_cle: str, coefficient: int) -> bool:
    minimum = data.ACCORD_PREALABLE_COEF_MIN.get(lettre_cle)
    return minimum is not None and coefficient >= minimum


def verifier_accord(numero: Optional[str], identifiant: str, lettre_cle: str, coefficient: int,
                    jour: Optional[date] = None) -> Optional[str]:
    """Renvoie la raison du refus, ou None si l'accord couvre l'acte (l'appelant le consomme)."""
    accord = data.ACCORDS.get(numero or "")
    if accord is None:
        return f"accord préalable requis pour {lettre_cle} {coefficient}"
    if accord["patient"] != identifiant or accord["lettre"] != lettre_cle:
        return f"l'accord {numero} ne concerne pas cet acte"
    if coefficient > accord["coefficient"]:
        return f"l'accord {numero} couvre au plus {lettre_cle} {accord['coefficient']}"
    if (jour or date.today()) > accord["expiration"]:
        return f"l'accord {numero} a expiré"
    if accord["utilise"]:
        return f"l'accord {numero} a déjà été utilisé"
    return None


def expiration_accord(jour: Optional[date] = None) -> date:
    return (jour or date.today()) + timedelta(days=data.DUREE_ACCORD_JOURS)


def remboursement(montant: Decimal, taux: int, plafond: Optional[Decimal]) -> Decimal:
    rembourse = (montant * taux / 100).quantize(Decimal("0.001"))
    return rembourse if plafond is None else min(rembourse, plafond)


def signer(*elements: object) -> str:
    """Signature HMAC-SHA256 : prouve que la feuille vient de la CNAM et n'a pas été modifiée."""
    contenu = "|".join(str(e) for e in elements).encode()
    return hmac.new(SECRET_SIGNATURE, contenu, hashlib.sha256).hexdigest()

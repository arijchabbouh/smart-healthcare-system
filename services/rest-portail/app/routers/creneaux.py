from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter

from .. import data
from ..models import Creneau

router = APIRouter(prefix="/creneaux", tags=["Créneaux"])


@router.get("", response_model=list[Creneau])
def lister_creneaux(specialite: Optional[str] = None, jour: Optional[date] = None,
                    disponible: bool = True):
    """Consulter les créneaux à venir (par défaut, seulement les libres)."""
    maintenant = datetime.now()
    resultat = [c for c in data.CRENEAUX.values() if c.disponible == disponible and c.debut > maintenant]
    if specialite:
        resultat = [c for c in resultat if c.specialite == specialite]
    if jour:
        resultat = [c for c in resultat if c.debut.date() == jour]
    return sorted(resultat, key=lambda c: c.debut)

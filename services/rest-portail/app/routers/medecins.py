from fastapi import APIRouter, HTTPException

from .. import data
from ..models import Medecin
from typing import Optional

router = APIRouter(prefix="/medecins", tags=["Medecins"])


def get_medecin_or_404(medecin_id: str) -> Medecin:
    """Fonction utilitaire réutilisée par plusieurs routes."""
    med = data.MEDECINS.get(medecin_id)
    if med is None:
        raise HTTPException(status_code=404, detail=f"Medecin {medecin_id} introuvable")
    return med


@router.get("/{medecin_id}", response_model=Medecin)
def lire_medecin(medecin_id: str):
    return get_medecin_or_404(medecin_id)

@router.get("", response_model=list[Medecin])
def lister_medecins(specialite: Optional[str] = None):
    resultat = []
    for med in data.MEDECINS.values():
        if specialite is None or med.specialite == specialite:
            resultat.append(med)
    return resultat
    

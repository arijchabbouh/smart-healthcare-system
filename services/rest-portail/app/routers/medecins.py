from typing import Optional

from fastapi import APIRouter, HTTPException, Response, status

from .. import data
from ..models import Medecin, MedecinCreate, StatutRendezVous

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


@router.post("", response_model=Medecin, status_code=status.HTTP_201_CREATED)
def creer_medecin(demande: MedecinCreate):
    """Ajouter un médecin ; ses créneaux des 5 prochains jours sont ouverts à la réservation."""
    medecin = Medecin(id=data.nouvel_id_medecin(), **demande.model_dump())
    data.MEDECINS[medecin.id] = medecin
    data.ajouter_creneaux([medecin])
    return medecin


@router.delete("/{medecin_id}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer_medecin(medecin_id: str):
    """Retirer un médecin sans rendez-vous confirmé, sauf le dernier de sa spécialité ; ses créneaux libres disparaissent."""
    medecin = get_medecin_or_404(medecin_id)
    if not any(m.specialite == medecin.specialite for m in data.MEDECINS.values() if m.id != medecin_id):
        raise HTTPException(status_code=409,
                            detail=f"Médecin {medecin_id} : dernier de la spécialité {medecin.specialite}")
    ses_creneaux = {c.id for c in data.CRENEAUX.values() if c.medecin_id == medecin_id}
    if any(r.creneau_id in ses_creneaux and r.statut == StatutRendezVous.CONFIRME
           for r in data.RENDEZ_VOUS.values()):
        raise HTTPException(status_code=409,
                            detail=f"Médecin {medecin_id} : rendez-vous confirmés à annuler d'abord")
    del data.MEDECINS[medecin_id]
    for id_ in ses_creneaux:
        if data.CRENEAUX[id_].disponible:
            del data.CRENEAUX[id_]
    return Response(status_code=status.HTTP_204_NO_CONTENT)

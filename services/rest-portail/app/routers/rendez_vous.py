from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Response, status

from .. import data
from ..models import (Creneau, RendezVous, RendezVousCreate, RendezVousUpdate,
                      StatutRendezVous)
from .patients import get_patient_or_404

router = APIRouter(prefix="/rendez-vous", tags=["Rendez-vous"])


def verifier_creneau_libre(creneau_id: int) -> Creneau:
    creneau = data.CRENEAUX.get(creneau_id)
    if creneau is None:
        raise HTTPException(status_code=404, detail=f"Créneau {creneau_id} introuvable")
    if not creneau.disponible:
        raise HTTPException(status_code=409, detail=f"Créneau {creneau_id} déjà réservé")
    return creneau


def verifier_parcours(patient_id: str, creneau: Creneau) -> None:
    """Filière privée (parcours coordonné) : un spécialiste exige une orientation du médecin de famille."""
    patient = get_patient_or_404(patient_id)
    if not patient.parcours_coordonne or creneau.specialite in data.SPECIALITES_ACCES_DIRECT:
        return
    limite = datetime.now() - timedelta(days=data.VALIDITE_ORIENTATION_JOURS)
    if not any(o.patient_id == patient_id and o.specialite == creneau.specialite and o.date >= limite
               for o in data.ORIENTATIONS.values()):
        raise HTTPException(status_code=409, detail=(
            f"Parcours coordonné : consultez d'abord votre médecin de famille, "
            f"qui doit vous orienter vers la spécialité « {creneau.specialite} »"))


def get_rdv_or_404(rdv_id: int) -> RendezVous:
    rdv = data.RENDEZ_VOUS.get(rdv_id)
    if rdv is None:
        raise HTTPException(status_code=404, detail=f"Rendez-vous {rdv_id} introuvable")
    return rdv


@router.post("", response_model=RendezVous, status_code=status.HTTP_201_CREATED)
def creer_rendez_vous(demande: RendezVousCreate):
    """Prendre un rendez-vous sur un créneau libre."""
    get_patient_or_404(demande.patient_id)
    creneau = verifier_creneau_libre(demande.creneau_id)
    verifier_parcours(demande.patient_id, creneau)
    # Toutes les vérifications sont faites avant de modifier quoi que ce soit
    creneau.disponible = False
    rdv = RendezVous(id=data.prochain_id(data.RENDEZ_VOUS), statut=StatutRendezVous.CONFIRME,
                     **demande.model_dump())
    data.RENDEZ_VOUS[rdv.id] = rdv
    return rdv


@router.get("", response_model=list[RendezVous])
def lister_rendez_vous(patient_id: Optional[str] = None):
    """Lister les rendez-vous, avec filtre optionnel par patient."""
    rdvs = data.RENDEZ_VOUS.values()
    if patient_id:
        rdvs = [r for r in rdvs if r.patient_id == patient_id]
    return list(rdvs)


@router.get("/{rdv_id}", response_model=RendezVous)
def lire_rendez_vous(rdv_id: int):
    return get_rdv_or_404(rdv_id)


@router.put("/{rdv_id}", response_model=RendezVous)
def deplacer_rendez_vous(rdv_id: int, maj: RendezVousUpdate):
    """Déplacer un rendez-vous : libère l'ancien créneau et réserve le nouveau."""
    rdv = get_rdv_or_404(rdv_id)
    if rdv.statut == StatutRendezVous.ANNULE:
        raise HTTPException(status_code=409, detail="Impossible de déplacer un rendez-vous annulé")
    nouveau = verifier_creneau_libre(maj.creneau_id)
    verifier_parcours(rdv.patient_id, nouveau)
    data.CRENEAUX[rdv.creneau_id].disponible = True
    nouveau.disponible = False
    rdv.creneau_id = nouveau.id
    return rdv


@router.delete("/{rdv_id}", status_code=status.HTTP_204_NO_CONTENT)
def annuler_rendez_vous(rdv_id: int):
    """Annuler : on garde une trace (statut ANNULE) et on libère le créneau."""
    rdv = get_rdv_or_404(rdv_id)
    if rdv.statut != StatutRendezVous.ANNULE:
        rdv.statut = StatutRendezVous.ANNULE
        data.CRENEAUX[rdv.creneau_id].disponible = True
    return Response(status_code=status.HTTP_204_NO_CONTENT)

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status

from .. import data
from ..models import (RendezVous, StatutRendezVous, StatutUrgence, TypeUrgence, Urgence,
                      UrgenceCreate)
from .patients import get_patient_or_404

router = APIRouter(prefix="/urgences", tags=["Urgences"])


@router.post("", response_model=Urgence, status_code=status.HTTP_201_CREATED)
def declencher_urgence(demande: UrgenceCreate):
    """Appelé par l'orchestrateur : envoie une ambulance ou réserve une consultation urgente.

    Simulation : l'urgence est enregistrée, mais rien de réel n'est déclenché.
    """
    patient = get_patient_or_404(demande.patient_id)
    rendez_vous_id = None

    if demande.simulation:
        details = "SIMULATION : aucune intervention réelle"
    elif demande.type == TypeUrgence.AMBULANCE:
        details = f"Ambulance SAMU dépêchée à l'adresse du patient ({patient.adresse})"
    else:
        libres = sorted((c for c in data.CRENEAUX.values()
                         if c.specialite == "urgences" and c.disponible), key=lambda c: c.debut)
        if not libres:
            raise HTTPException(status_code=409, detail="Aucun créneau d'urgence disponible")
        creneau = libres[0]
        creneau.disponible = False
        rdv = RendezVous(id=data.prochain_id(data.RENDEZ_VOUS), patient_id=patient.id,
                         creneau_id=creneau.id, motif=f"URGENCE : {demande.motif}",
                         statut=StatutRendezVous.CONFIRME, urgence=True)
        data.RENDEZ_VOUS[rdv.id] = rdv
        rendez_vous_id = rdv.id
        details = f"Consultation urgente réservée le {creneau.debut:%d/%m/%Y à %Hh%M}"

    urgence = Urgence(id=data.prochain_id(data.URGENCES), statut=StatutUrgence.EN_COURS,
                      details=details, cree_le=datetime.now(timezone.utc),
                      rendez_vous_id=rendez_vous_id, **demande.model_dump())
    data.URGENCES[urgence.id] = urgence
    return urgence


@router.get("", response_model=list[Urgence])
def lister_urgences(simulation: bool = False):
    """Les urgences réelles (ou les simulations), de la plus récente à la plus ancienne."""
    urgences = [u for u in data.URGENCES.values() if u.simulation == simulation]
    return sorted(urgences, key=lambda u: u.cree_le, reverse=True)


@router.get("/{urgence_id}", response_model=Urgence)
def lire_urgence(urgence_id: int):
    urgence = data.URGENCES.get(urgence_id)
    if urgence is None:
        raise HTTPException(status_code=404, detail=f"Urgence {urgence_id} introuvable")
    return urgence

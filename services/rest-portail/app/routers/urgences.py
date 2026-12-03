from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, status

from .. import data
from ..models import (RendezVous, StatutRendezVous, StatutUrgence, TypeUrgence, Urgence,
                      UrgenceCreate)
from .patients import get_patient_or_404

router = APIRouter(prefix="/urgences", tags=["Urgences"])

DELAI_CONSULTATION_URGENTE = timedelta(hours=4)  # au-delà : orientation vers les urgences
SAMU = "Demande transmise au SAMU 190 (simulé)"   # aucune ambulance réelle n'est appelée


def premier_creneau_urgent():
    """Le premier créneau « urgences » libre dans les 4 heures, sinon 409 (jamais le lendemain)."""
    maintenant = datetime.now()
    libres = sorted((c for c in data.CRENEAUX.values()
                     if c.specialite == "urgences" and c.disponible
                     and maintenant < c.debut <= maintenant + DELAI_CONSULTATION_URGENTE),
                    key=lambda c: c.debut)
    if not libres:
        raise HTTPException(status_code=409, detail="Aucun créneau d'urgence dans les 4 heures")
    return libres[0]


@router.post("", response_model=Urgence, status_code=status.HTTP_201_CREATED)
def declencher_urgence(demande: UrgenceCreate):
    """Appelé par l'orchestrateur, après la régulation : demande d'ambulance au SAMU 190 (simulé),
    consultation urgente dans les 4 heures (409 sinon), ou orientation vers les urgences.

    Simulation : l'urgence est enregistrée, mais rien de réel n'est déclenché.
    """
    patient = get_patient_or_404(demande.patient_id)
    rendez_vous_id = None
    consultation = demande.type == TypeUrgence.CONSULTATION_URGENTE

    if demande.simulation:
        if consultation:
            premier_creneau_urgent()  # même réponse qu'en vrai, sans rien réserver
        details = "SIMULATION : aucune intervention réelle"
    elif demande.type == TypeUrgence.AMBULANCE:
        contact = patient.contact_urgence
        prevenir = f" ; personne à prévenir : {contact.nom} ({contact.lien}), {contact.telephone}" if contact else ""
        details = f"{SAMU} : ambulance vers {patient.adresse} ({patient.gouvernorat}){prevenir}"
    elif demande.type == TypeUrgence.ORIENTATION_URGENCES:
        details = f"{SAMU} : orientation vers les urgences le jour même"
    else:
        creneau = premier_creneau_urgent()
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

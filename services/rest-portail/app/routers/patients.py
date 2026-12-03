from datetime import datetime

from fastapi import APIRouter, HTTPException

from .. import data
from ..models import (Consentement, Consentements, ConsentementUpdate, Ordonnance, Orientation,
                      Patient, PatientUpdate, TypeConsentement)

router = APIRouter(prefix="/patients", tags=["Patients"])


def get_patient_or_404(patient_id: str) -> Patient:
    """Fonction utilitaire réutilisée par plusieurs routes."""
    patient = data.PATIENTS.get(patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} introuvable")
    return patient


@router.get("/{patient_id}", response_model=Patient)
def lire_patient(patient_id: str):
    """Consulter le profil d'un patient."""
    return get_patient_or_404(patient_id)


@router.put("/{patient_id}", response_model=Patient)
def modifier_patient(patient_id: str, maj: PatientUpdate):
    """Mettre à jour les coordonnées (seuls les champs envoyés sont modifiés)."""
    patient = get_patient_or_404(patient_id)
    modifie = Patient(**{**patient.model_dump(), **maj.model_dump(exclude_unset=True)})
    data.PATIENTS[patient_id] = modifie
    return modifie


@router.get("/{patient_id}/ordonnances", response_model=list[Ordonnance])
def lister_ordonnances(patient_id: str):
    """Historique des ordonnances, de la plus récente à la plus ancienne."""
    get_patient_or_404(patient_id)
    ordonnances = [o for o in data.ORDONNANCES.values() if o.patient_id == patient_id]
    return sorted(ordonnances, key=lambda o: o.date, reverse=True)


@router.get("/{patient_id}/orientations", response_model=list[Orientation])
def lister_orientations(patient_id: str):
    get_patient_or_404(patient_id)
    return [o for o in data.ORIENTATIONS.values() if o.patient_id == patient_id]


# ---------- Consentement (trace écrite datée, révocable à tout moment : art. 27) ----------
def consentements_actuels(patient_id: str) -> dict[str, Consentement]:
    actuels: dict[str, Consentement] = {}
    for decision in data.CONSENTEMENTS.get(patient_id, []):
        actuels[decision.type] = decision  # la plus récente l'emporte
    return actuels


@router.get("/{patient_id}/consentements", response_model=Consentements)
def lire_consentements(patient_id: str):
    get_patient_or_404(patient_id)
    return Consentements(actuels=list(consentements_actuels(patient_id).values()),
                         historique=data.CONSENTEMENTS.get(patient_id, []))


@router.put("/{patient_id}/consentements/{type_consentement}", response_model=Consentement)
def decider_consentement(patient_id: str, type_consentement: TypeConsentement, decision: ConsentementUpdate):
    """Accorder ou retirer un consentement : la décision est ajoutée à l'historique, rien n'est effacé."""
    get_patient_or_404(patient_id)
    nouvelle = Consentement(type=type_consentement, accorde=decision.accorde, date=datetime.now(),
                            version_information=data.VERSION_INFORMATION)
    data.CONSENTEMENTS.setdefault(patient_id, []).append(nouvelle)
    return nouvelle


# ---------- Droit d'accès : copie des données (art. 32) ----------
@router.get("/{patient_id}/export")
def exporter(patient_id: str):
    """Toutes les données du portail concernant le patient, dans un format lisible (JSON)."""
    patient = get_patient_or_404(patient_id)
    return {
        "genere_le": datetime.now().isoformat(timespec="seconds"),
        "profil": patient,
        "ordonnances": lister_ordonnances(patient_id),
        "rendez_vous": [r for r in data.RENDEZ_VOUS.values() if r.patient_id == patient_id],
        "orientations": lister_orientations(patient_id),
        "urgences": [u for u in data.URGENCES.values() if u.patient_id == patient_id and not u.simulation],
        "consentements": lire_consentements(patient_id),
    }

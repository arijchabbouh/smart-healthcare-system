from fastapi import APIRouter, HTTPException

from .. import data
from ..models import Ordonnance, Patient, PatientUpdate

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
    modifie = patient.model_copy(update=maj.model_dump(exclude_unset=True))
    data.PATIENTS[patient_id] = modifie
    return modifie


@router.get("/{patient_id}/ordonnances", response_model=list[Ordonnance])
def lister_ordonnances(patient_id: str):
    """Historique des ordonnances, de la plus récente à la plus ancienne."""
    get_patient_or_404(patient_id)
    ordonnances = [o for o in data.ORDONNANCES.values() if o.patient_id == patient_id]
    return sorted(ordonnances, key=lambda o: o.date, reverse=True)

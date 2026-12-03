from datetime import datetime

from fastapi import APIRouter, HTTPException, status

from .. import data
from ..models import Orientation, OrientationCreate
from .patients import get_patient_or_404

router = APIRouter(prefix="/orientations", tags=["Parcours coordonné"])


@router.post("", response_model=Orientation, status_code=status.HTTP_201_CREATED)
def orienter(demande: OrientationCreate):
    """Le médecin de famille oriente son patient vers un spécialiste (valable 90 jours)."""
    patient = get_patient_or_404(demande.patient_id)
    if demande.medecin_id != patient.medecin_famille:
        raise HTTPException(status_code=403, detail="Seul le médecin de famille du patient peut l'orienter")
    if not any(m.specialite == demande.specialite for m in data.MEDECINS.values()):
        raise HTTPException(status_code=422, detail=f"Spécialité inconnue : {demande.specialite}")
    orientation = Orientation(id=data.prochain_id(data.ORIENTATIONS), date=datetime.now(),
                              **demande.model_dump())
    data.ORIENTATIONS[orientation.id] = orientation
    return orientation

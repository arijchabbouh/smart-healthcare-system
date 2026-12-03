"""Point d'entrée du service REST : Portail Patient & Prise de rendez-vous."""
from fastapi import FastAPI

from .routers import creneaux, medecins, orientations, patients, rendez_vous, urgences

app = FastAPI(
    title="Portail Patient & Rendez-vous",
    description="Service REST de la plateforme Smart Healthcare : profil patient, "
                "créneaux, rendez-vous, ordonnances et demandes d'urgence.",
    version="1.0.0",
)

app.include_router(patients.router)
app.include_router(medecins.router)
app.include_router(creneaux.router)
app.include_router(rendez_vous.router)
app.include_router(urgences.router)
app.include_router(orientations.router)


@app.get("/health", tags=["Supervision"])
def health():
    """Permet à Docker et à la gateway de vérifier que le service est vivant."""
    return {"status": "ok", "service": "rest-portail"}

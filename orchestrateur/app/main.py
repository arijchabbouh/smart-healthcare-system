"""Orchestrateur : exécute le workflow d'urgence à chaque alerte critique reçue en gRPC."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from . import data, ecouteur
from .models import DemandeSimulation, Workflow
from .workflow import executer_workflow

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    """Au démarrage : lancer l'écoute des alertes gRPC. À l'arrêt : la stopper."""
    arret = ecouteur.demarrer()
    yield
    arret.set()


app = FastAPI(title="Orchestrateur du workflow d'urgence", version="1.0.0", lifespan=cycle_de_vie)


@app.get("/health", tags=["Supervision"])
def health():
    return {"status": "ok", "service": "orchestrateur"}


@app.get("/workflows", response_model=list[Workflow], tags=["Workflows"])
def lister_workflows():
    """Historique des workflows, du plus récent au plus ancien, avec chaque étape (statut, durée)."""
    return sorted(data.WORKFLOWS.values(), key=lambda w: w.debut, reverse=True)


@app.get("/workflows/{workflow_id}", response_model=Workflow, tags=["Workflows"])
def lire_workflow(workflow_id: str):
    wf = data.WORKFLOWS.get(workflow_id)
    if wf is None:
        raise HTTPException(status_code=404, detail=f"Workflow {workflow_id} introuvable")
    return wf


@app.post("/workflows/simuler", response_model=Workflow, status_code=201, tags=["Workflows"])
def simuler(demande: DemandeSimulation):
    """Déclenche le workflow sans capteur (démonstration).

    Fonction « def » (pas « async ») : FastAPI l'exécute dans un thread, les appels bloquants
    vers les autres services ne gèlent donc pas le serveur.
    """
    message = demande.message or f"{demande.type_alerte.value} : {demande.valeur:g} (simulation)"
    return executer_workflow(demande.patient_id, demande.type_alerte.value, demande.valeur,
                             message, source="SIMULATION")

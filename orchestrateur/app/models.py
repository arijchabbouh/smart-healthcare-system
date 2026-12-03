"""Schémas Pydantic de l'orchestrateur : une demande de simulation et la trace d'un workflow."""
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TypeAlerte(str, Enum):
    """Mêmes noms que l'énumération TypeAlerte de proto/telemetrie.proto."""
    TACHYCARDIE = "TACHYCARDIE"
    BRADYCARDIE = "BRADYCARDIE"
    DETRESSE_RESPIRATOIRE = "DETRESSE_RESPIRATOIRE"
    CHUTE = "CHUTE"
    HYPERTENSION = "HYPERTENSION"
    FIEVRE = "FIEVRE"


class DemandeSimulation(BaseModel):
    patient_id: str = Field(pattern=r"^P\d{3}$", examples=["P001"])
    type_alerte: TypeAlerte
    valeur: float = Field(examples=[168])
    message: Optional[str] = None


class Regulation(BaseModel):
    """Décision du médecin régulateur (simulée)."""
    heure: datetime
    regulateur: str
    decision: str
    intervention: str        # AMBULANCE, CONSULTATION_URGENTE, ORIENTATION_URGENCES
    motif: str


class Etape(BaseModel):
    numero: int
    protocole: str           # gRPC, SAMU 190, REST, SOAP, GraphQL
    operation: str
    statut: str              # OK, REFUS, ECHEC
    duree_ms: int
    detail: str = ""


class Workflow(BaseModel):
    id: str
    source: str              # CAPTEUR (alerte gRPC réelle) ou SIMULATION
    patient_id: str
    alerte_type: str
    alerte_message: str
    valeur: float
    statut: str = "EN_COURS"  # EN_COURS, TERMINE, ECHEC
    debut: datetime
    duree_ms: int = 0
    intervention: Optional[str] = None
    prise_en_charge: Optional[str] = None
    fiche_id: Optional[int] = None
    etapes: list[Etape] = []
    regulations: list[Regulation] = []  # décisions du SAMU 190 (simulées), dans l'ordre
    alertes_suivantes: list[str] = []  # alertes rattachées tant que l'intervention est ouverte

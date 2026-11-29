"""Schémas Pydantic : la forme des données qui entrent et sortent de l'API."""
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ---------- Énumérations (valeurs autorisées) ----------
class StatutRendezVous(str, Enum):
    CONFIRME = "CONFIRME"
    ANNULE = "ANNULE"


class TypeUrgence(str, Enum):
    AMBULANCE = "AMBULANCE"
    CONSULTATION_URGENTE = "CONSULTATION_URGENTE"


class StatutUrgence(str, Enum):
    EN_COURS = "EN_COURS"
    TERMINEE = "TERMINEE"


# ---------- Patient ----------
class PatientBase(BaseModel):
    telephone: str
    email: str
    adresse: str


class Patient(PatientBase):
    id: str
    nom: str
    prenom: str
    date_naissance: str


class PatientUpdate(BaseModel):
    """Seules les coordonnées sont modifiables, et toutes sont optionnelles."""
    telephone: Optional[str] = None
    email: Optional[str] = None
    adresse: Optional[str] = None


# ---------- Médecin et créneau ----------
class Medecin(BaseModel):
    id: str
    nom: str
    specialite: str


class Creneau(BaseModel):
    id: int
    medecin_id: str
    specialite: str
    debut: datetime
    disponible: bool = True


# ---------- Rendez-vous ----------
class RendezVousBase(BaseModel):
    patient_id: str
    creneau_id: int
    motif: str = Field(min_length=3)


class RendezVousCreate(RendezVousBase):
    """Ce que le client envoie : pas d'id, pas de statut."""


class RendezVousUpdate(BaseModel):
    """Seule modification autorisée : déplacer le rendez-vous."""
    creneau_id: int


class RendezVous(RendezVousBase):
    """Ce que le serveur renvoie."""
    id: int
    statut: StatutRendezVous


# ---------- Ordonnance ----------
class Ordonnance(BaseModel):
    id: int
    patient_id: str
    medecin_id: str
    date: str
    medicaments: list[str]


# ---------- Urgence ----------
class UrgenceBase(BaseModel):
    patient_id: str
    type: TypeUrgence
    motif: str = Field(min_length=3)


class UrgenceCreate(UrgenceBase):
    """Envoyé par l'orchestrateur lors d'une alerte."""


class Urgence(UrgenceBase):
    id: int
    statut: StatutUrgence
    details: str
    cree_le: datetime
    rendez_vous_id: Optional[int] = None

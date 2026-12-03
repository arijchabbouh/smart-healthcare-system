"""Données fictives du tableau de bord médical (mêmes patients P001 à P005 que les autres services)."""
from contextvars import ContextVar
from datetime import date
from typing import Optional

DOSSIERS: dict[str, dict] = {
    "P001": {"nom": "Ben Salah", "prenom": "Ahmed", "age": 67, "allergies": ["Pénicilline"], "groupe_sanguin": "A+",
             "service": "cardiologie",
             "pathologies": ["Insuffisance cardiaque", "Hypertension artérielle"], "risque": "ELEVE",
             "traitements": [("Bisoprolol 5 mg", "1 cp le matin"), ("Furosémide 40 mg", "1 cp le matin"),
                             ("Ramipril 5 mg", "1 cp le soir")]},
    "P002": {"nom": "Trabelsi", "prenom": "Fatma", "age": 54, "allergies": [], "groupe_sanguin": "O+",
             "service": "pneumologie",
             "pathologies": ["BPCO"], "risque": "MOYEN",
             "traitements": [("Tiotropium 18 µg", "1 inhalation par jour"),
                             ("Salbutamol spray", "si essoufflement")]},
    "P003": {"nom": "Gharbi", "prenom": "Mohamed", "age": 78, "allergies": ["Aspirine", "Iode"], "groupe_sanguin": "B+",
             "service": "geriatrie",
             "pathologies": ["Diabète type 2", "Fracture du col du fémur"], "risque": "ELEVE",
             "traitements": [("Metformine 850 mg", "1 cp matin et soir"), ("Vitamine D3", "1 ampoule par mois")]},
    "P004": {"nom": "Haddad", "prenom": "Leila", "age": 35, "allergies": [], "groupe_sanguin": "AB-",
             "service": "cardiologie",
             "pathologies": ["Arythmie"], "risque": "FAIBLE", "traitements": []},
    "P005": {"nom": "Jaziri", "prenom": "Youssef", "age": 45, "allergies": ["Arachide"], "groupe_sanguin": "O-",
             "service": "pneumologie",
             "pathologies": ["Asthme"], "risque": "MOYEN",
             "traitements": [("Salbutamol spray", "si crise")]},
}

_SOINS_INITIAUX = [
    {"patient_id": "P001", "date": date(2026, 6, 2), "type": "CONSULTATION", "description": "Suivi cardiologique", "cout": 55.0},
    {"patient_id": "P001", "date": date(2026, 9, 15), "type": "EXAMEN", "description": "Échographie cardiaque", "cout": 120.0},
    {"patient_id": "P001", "date": date(2026, 10, 14), "type": "CONSULTATION", "description": "Ajustement du traitement", "cout": 55.0},
    {"patient_id": "P002", "date": date(2026, 9, 30), "type": "CONSULTATION", "description": "Contrôle BPCO", "cout": 55.0},
    {"patient_id": "P002", "date": date(2026, 9, 30), "type": "EXAMEN", "description": "Spirométrie", "cout": 40.0},
    {"patient_id": "P003", "date": date(2026, 3, 8), "type": "HOSPITALISATION", "description": "Rééducation après fracture", "cout": 900.0},
    {"patient_id": "P003", "date": date(2026, 11, 5), "type": "CONSULTATION", "description": "Bilan gériatrique", "cout": 55.0},
    {"patient_id": "P004", "date": date(2026, 7, 21), "type": "EXAMEN", "description": "Holter ECG 24 h", "cout": 80.0},
    {"patient_id": "P005", "date": date(2026, 4, 11), "type": "URGENCE", "description": "Crise d'asthme", "cout": 60.0},
]

SOINS: list[dict] = [dict(s) for s in _SOINS_INITIAUX]

# Fiches d'urgence créées par l'orchestrateur (id → fiche), vide au démarrage
FICHES: dict[int, dict] = {}


# Patients consultés par la requête en cours (journal d'accès de la gateway)
CONSULTES: ContextVar[Optional[set]] = ContextVar("consultes", default=None)


def noter_consultation(patient_id: str) -> None:
    consultes = CONSULTES.get()
    if consultes is not None:
        consultes.add(patient_id)


def reinitialiser() -> None:
    """Remet les données à leur état initial (utilisé par les tests)."""
    SOINS[:] = [dict(s) for s in _SOINS_INITIAUX]
    FICHES.clear()

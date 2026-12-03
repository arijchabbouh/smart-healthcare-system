"""Régulation médicale du SAMU 190, SIMULÉE.

En Tunisie, l'appel au 190 est pris par un permanencier (PARM) puis par un médecin régulateur, qui
décide de la réponse (SMUR, ambulance, orientation…). Ici, aucune centrale réelle n'est contactée :
la décision est validée automatiquement et tracée (heure, régulateur, décision) pour être relue.
"""
from datetime import datetime, timezone

from .models import Regulation

REGULATEUR = "Médecin régulateur SAMU 190 (validation automatique simulée)"

DECISIONS = {
    "AMBULANCE": "Demande validée : ambulance vers le domicile du patient",
    "CONSULTATION_URGENTE": "Demande validée : consultation urgente dans les 4 heures",
    "ORIENTATION_URGENCES": "Aucun créneau d'urgence dans les 4 heures : orientation vers les urgences le jour même",
}


def reguler(intervention: str, motif: str) -> Regulation:
    return Regulation(heure=datetime.now(timezone.utc), regulateur=REGULATEUR,
                      decision=DECISIONS[intervention], intervention=intervention, motif=motif)

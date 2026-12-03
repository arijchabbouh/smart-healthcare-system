"""Données fictives en mémoire (remplaçables par une vraie base de données)."""
import itertools
from datetime import datetime, timedelta

from .models import Creneau, Medecin, Ordonnance, Patient, RendezVous, Urgence

PATIENTS: dict[str, Patient] = {
    p.id: p
    for p in [
        Patient(id="P001", nom="Ben Salah", prenom="Ahmed", date_naissance="1959-03-12",
                telephone="+216 98 123 456", email="ahmed.bensalah@mail.tn", adresse="Ariana"),
        Patient(id="P002", nom="Trabelsi", prenom="Fatma", date_naissance="1972-07-25",
                telephone="+216 22 456 789", email="fatma.trabelsi@mail.tn", adresse="Tunis"),
        Patient(id="P003", nom="Gharbi", prenom="Mohamed", date_naissance="1948-11-02",
                telephone="+216 55 789 012", email="mohamed.gharbi@mail.tn", adresse="Sousse"),
        Patient(id="P004", nom="Haddad", prenom="Leila", date_naissance="1991-01-18",
                telephone="+216 97 345 678", email="leila.haddad@mail.tn", adresse="Sfax"),
        Patient(id="P005", nom="Jaziri", prenom="Youssef", date_naissance="1981-05-30",
                telephone="+216 29 901 234", email="youssef.jaziri@mail.tn", adresse="Bizerte"),
    ]
}

# Copie de l'état initial, pour pouvoir revenir en arrière dans les tests
_PATIENTS_INITIAUX = {id_: p.model_copy() for id_, p in PATIENTS.items()}

MEDECINS: dict[str, Medecin] = {
    m.id: m
    for m in [
        Medecin(id="M01", nom="Dr. Karim Mejri", specialite="cardiologie"),
        Medecin(id="M02", nom="Dr. Sonia Ayari", specialite="pneumologie"),
        Medecin(id="M03", nom="Dr. Hichem Zouari", specialite="geriatrie"),
        Medecin(id="M04", nom="Dr. Ines Chaabane", specialite="urgences"),
    ]
}


_MEDECINS_INITIAUX = dict(MEDECINS)

# Compteurs : un id supprimé n'est jamais réutilisé (d'anciennes ordonnances peuvent le citer)
_prochain_medecin = itertools.count(len(MEDECINS) + 1)
_prochain_creneau = itertools.count(1)


def nouvel_id_medecin() -> str:
    return f"M{next(_prochain_medecin):02d}"


def _ajouter(medecin: Medecin, debut: datetime) -> None:
    id_ = next(_prochain_creneau)
    CRENEAUX[id_] = Creneau(id=id_, medecin_id=medecin.id, specialite=medecin.specialite, debut=debut)


def ajouter_creneaux(medecins: list[Medecin]) -> None:
    """Sur les 5 prochains jours (heure locale, TZ=Africa/Tunis dans Docker).

    Spécialistes : 4 créneaux par jour (9h, 10h, 11h, 14h), à partir de demain.
    Urgences : une garde, un créneau par heure, 24 h sur 24, à partir de l'heure suivante.
    """
    maintenant = datetime.now().replace(minute=0, second=0, microsecond=0)
    demain = maintenant + timedelta(days=1)
    for medecin in medecins:
        if medecin.specialite == "urgences":
            for heure in range(1, 5 * 24 + 1):
                _ajouter(medecin, maintenant + timedelta(hours=heure))
        else:
            for jour in range(5):
                for heure in (9, 10, 11, 14):
                    _ajouter(medecin, (demain + timedelta(days=jour)).replace(hour=heure))


CRENEAUX: dict[int, Creneau] = {}
ajouter_creneaux(list(MEDECINS.values()))

ORDONNANCES: dict[int, Ordonnance] = {
    o.id: o
    for o in [
        Ordonnance(id=1, patient_id="P001", medecin_id="M01", date="2026-10-14",
                   medicaments=["Bisoprolol 5 mg", "Furosémide 40 mg", "Ramipril 5 mg"]),
        Ordonnance(id=2, patient_id="P002", medecin_id="M02", date="2026-09-30",
                   medicaments=["Tiotropium 18 µg", "Salbutamol spray"]),
        Ordonnance(id=3, patient_id="P003", medecin_id="M03", date="2026-11-05",
                   medicaments=["Metformine 850 mg", "Vitamine D3"]),
        Ordonnance(id=4, patient_id="P001", medecin_id="M01", date="2026-06-02",
                   medicaments=["Bisoprolol 2.5 mg", "Furosémide 20 mg"]),
    ]
}

# Ressources créées pendant l'exécution (vides au démarrage)
RENDEZ_VOUS: dict[int, RendezVous] = {}
URGENCES: dict[int, Urgence] = {}


def prochain_id(table: dict) -> int:
    """Génère l'identifiant suivant, comme un AUTO_INCREMENT en SQL."""
    return max(table, default=0) + 1


def reinitialiser() -> None:
    """Remet les données à leur état initial (utilisé par les tests)."""
    PATIENTS.update({id_: p.model_copy() for id_, p in _PATIENTS_INITIAUX.items()})
    global _prochain_medecin, _prochain_creneau
    MEDECINS.clear()
    MEDECINS.update(_MEDECINS_INITIAUX)
    _prochain_medecin, _prochain_creneau = itertools.count(len(MEDECINS) + 1), itertools.count(1)
    CRENEAUX.clear()
    ajouter_creneaux(list(MEDECINS.values()))
    RENDEZ_VOUS.clear()
    URGENCES.clear()

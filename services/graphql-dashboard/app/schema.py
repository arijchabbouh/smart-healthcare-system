"""Schéma GraphQL (Strawberry) : chaque classe Python devient un type du SDL."""
from collections import defaultdict
from datetime import date, datetime, timezone
from enum import Enum
from typing import Optional

import strawberry

from . import data, telemetrie


# ---------- Énumérations ----------
@strawberry.enum
class NiveauRisque(Enum):
    FAIBLE = "FAIBLE"
    MOYEN = "MOYEN"
    ELEVE = "ELEVE"


@strawberry.enum
class TypeSoin(Enum):
    CONSULTATION = "CONSULTATION"
    EXAMEN = "EXAMEN"
    HOSPITALISATION = "HOSPITALISATION"
    URGENCE = "URGENCE"


@strawberry.enum
class StatutFiche(Enum):
    OUVERTE = "OUVERTE"
    PRISE_EN_CHARGE = "PRISE_EN_CHARGE"
    CLOTUREE = "CLOTUREE"


# Une fiche avance dans un seul sens : OUVERTE → PRISE_EN_CHARGE → CLOTUREE
STATUT_SUIVANT = {"OUVERTE": "PRISE_EN_CHARGE", "PRISE_EN_CHARGE": "CLOTUREE"}


@strawberry.enum
class Regroupement(Enum):
    MOIS = "MOIS"
    TYPE = "TYPE"


ORDRE_RISQUE = {"FAIBLE": 1, "MOYEN": 2, "ELEVE": 3}


# ---------- Types simples ----------
@strawberry.type
class Medicament:
    nom: str
    posologie: str


@strawberry.type
class Soin:
    date: date
    type: TypeSoin
    description: str
    cout: float


@strawberry.type
class Agregat:
    cle: str
    nombre: int
    cout_total: float


@strawberry.type
class ConstanteVitale:
    horodatage: datetime
    frequence_cardiaque: int
    spo2: int
    tension_systolique: int
    tension_diastolique: int
    temperature: float


@strawberry.type
class AlerteSante:
    id: str
    type: str
    niveau: str
    valeur: float
    message: str
    horodatage: datetime


def _date(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


# ---------- Patient : chaque champ « calculé » n'est exécuté que s'il est demandé ----------
@strawberry.type
class Patient:
    id: str
    nom: str
    prenom: str
    age: int
    service: str
    pathologies: list[str]
    niveau_risque: NiveauRisque
    allergies: list[str]
    groupe_sanguin: str

    @strawberry.field(description="Traitement en cours")
    def traitement_en_cours(self) -> list[Medicament]:
        return [Medicament(nom=n, posologie=p) for n, p in data.DOSSIERS[self.id]["traitements"]]

    @strawberry.field(description="Dernières constantes vitales (via gRPC, seulement si demandé)")
    def dernieres_constantes(self, limite: int = 5) -> list[ConstanteVitale]:
        return [ConstanteVitale(horodatage=_date(m.horodatage_ms),
                                frequence_cardiaque=m.frequence_cardiaque, spo2=m.spo2,
                                tension_systolique=m.tension_systolique,
                                tension_diastolique=m.tension_diastolique,
                                temperature=round(m.temperature, 1))
                for m in telemetrie.dernieres_mesures(self.id, limite)]

    @strawberry.field(description="Alertes récentes (via gRPC, seulement si demandé)")
    def alertes_recentes(self, limite: int = 5) -> list[AlerteSante]:
        return [AlerteSante(id=a.id, type=telemetrie.nom_type(a.type),
                            niveau=telemetrie.nom_niveau(a.niveau), valeur=round(a.valeur, 2),
                            message=a.message, horodatage=_date(a.horodatage_ms))
                for a in telemetrie.alertes_recentes(self.id, limite)]

    @strawberry.field(description="Historique de soins, filtrable")
    def historique_soins(self, type: Optional[TypeSoin] = None,
                         depuis: Optional[date] = None) -> list[Soin]:
        soins = [s for s in data.SOINS if s["patient_id"] == self.id
                 and (type is None or s["type"] == type.value)
                 and (depuis is None or s["date"] >= depuis)]
        return [Soin(date=s["date"], type=TypeSoin(s["type"]), description=s["description"],
                     cout=s["cout"]) for s in sorted(soins, key=lambda s: s["date"], reverse=True)]

    @strawberry.field(description="Agrégation de l'historique : le serveur calcule, le client reçoit peu")
    def resume_soins(self, par: Regroupement = Regroupement.TYPE) -> list[Agregat]:
        groupes: dict[str, list[float]] = defaultdict(list)
        for s in data.SOINS:
            if s["patient_id"] == self.id:
                cle = s["type"] if par == Regroupement.TYPE else s["date"].strftime("%Y-%m")
                groupes[cle].append(s["cout"])
        return [Agregat(cle=k, nombre=len(v), cout_total=sum(v)) for k, v in sorted(groupes.items())]

    @strawberry.field
    def fiches_urgence(self) -> list["FicheUrgence"]:
        return [fiche_depuis(f) for f in data.FICHES.values() if f["patient_id"] == self.id]


def patient_depuis(patient_id: str) -> Optional[Patient]:
    d = data.DOSSIERS.get(patient_id)
    if d is None:
        return None
    data.noter_consultation(patient_id)
    return Patient(id=patient_id, nom=d["nom"], prenom=d["prenom"], age=d["age"],
                   service=d["service"], pathologies=d["pathologies"],
                   allergies=d["allergies"], groupe_sanguin=d["groupe_sanguin"],
                   niveau_risque=NiveauRisque(d["risque"]))


# ---------- Fiche d'urgence (créée par l'orchestrateur) ----------
@strawberry.type
class FicheUrgence:
    id: int
    patient_id: str
    workflow_id: str
    alerte_type: str
    alerte_message: str
    valeur_mesuree: float
    droits_ouverts: Optional[bool]
    prise_en_charge: str
    taux_prise_en_charge: int
    antecedents: list[str]
    intervention: str
    details_intervention: str
    simulation: bool
    statut: StatutFiche
    cree_le: datetime

    @strawberry.field
    def patient(self) -> Optional[Patient]:
        return patient_depuis(self.patient_id)


def fiche_depuis(f: dict) -> FicheUrgence:
    data.noter_consultation(f["patient_id"])
    return FicheUrgence(**{**f, "statut": StatutFiche(f["statut"])})


@strawberry.input
class FicheUrgenceInput:
    patient_id: str
    workflow_id: str
    alerte_type: str
    alerte_message: str
    valeur_mesuree: float
    droits_ouverts: Optional[bool] = None
    prise_en_charge: str = "Inconnue"
    taux_prise_en_charge: int = 0
    antecedents: list[str] = strawberry.field(default_factory=list)
    intervention: str
    details_intervention: str = ""
    simulation: bool = False


@strawberry.input
class FiltrePatients:
    service: Optional[str] = None
    pathologie: Optional[str] = None
    niveau_risque: Optional[NiveauRisque] = None
    niveau_risque_minimum: Optional[NiveauRisque] = None


@strawberry.type
class Statistiques:
    nombre_patients: int
    patients_par_risque: list[Agregat]
    fiches_ouvertes: int
    fiches_total: int


# ---------- Requêtes ----------
@strawberry.type
class Query:
    @strawberry.field(description="Un dossier patient complet, en une seule requête")
    def patient(self, id: str) -> Optional[Patient]:
        return patient_depuis(id)

    @strawberry.field(description="Filtrage dynamique par service, pathologie ou niveau de risque")
    def patients(self, filtre: Optional[FiltrePatients] = None) -> list[Patient]:
        f = filtre or FiltrePatients()
        resultat = []
        for pid, d in data.DOSSIERS.items():
            if f.service and d["service"].lower() != f.service.lower():
                continue
            if f.pathologie and not any(f.pathologie.lower() in p.lower() for p in d["pathologies"]):
                continue
            if f.niveau_risque and d["risque"] != f.niveau_risque.value:
                continue
            if f.niveau_risque_minimum and \
                    ORDRE_RISQUE[d["risque"]] < ORDRE_RISQUE[f.niveau_risque_minimum.value]:
                continue
            resultat.append(patient_depuis(pid))
        return resultat

    @strawberry.field
    def fiches_urgence(self, statut: Optional[StatutFiche] = None) -> list[FicheUrgence]:
        fiches = [f for f in data.FICHES.values() if statut is None or f["statut"] == statut.value]
        return [fiche_depuis(f) for f in sorted(fiches, key=lambda f: f["cree_le"], reverse=True)]

    @strawberry.field
    def fiche_urgence(self, id: int) -> Optional[FicheUrgence]:
        f = data.FICHES.get(id)
        return fiche_depuis(f) if f else None

    @strawberry.field
    def statistiques(self) -> Statistiques:
        par_risque: dict[str, int] = defaultdict(int)
        for d in data.DOSSIERS.values():
            par_risque[d["risque"]] += 1
        reelles = [f for f in data.FICHES.values() if not f["simulation"]]
        return Statistiques(
            nombre_patients=len(data.DOSSIERS),
            patients_par_risque=[Agregat(cle=k, nombre=v, cout_total=0) for k, v in par_risque.items()],
            fiches_ouvertes=sum(f["statut"] == "OUVERTE" for f in reelles),
            fiches_total=len(reelles))


# ---------- Mutations ----------
@strawberry.type
class Mutation:
    @strawberry.mutation(description="Appelée par l'orchestrateur à la fin du workflow d'urgence")
    def creer_fiche_urgence(self, fiche: FicheUrgenceInput) -> FicheUrgence:
        if fiche.patient_id not in data.DOSSIERS:
            raise ValueError(f"Patient {fiche.patient_id} inconnu")
        nouvel_id = max(data.FICHES, default=0) + 1
        enregistrement = {**strawberry.asdict(fiche), "id": nouvel_id, "statut": "OUVERTE",
                          "cree_le": datetime.now(timezone.utc)}
        data.FICHES[nouvel_id] = enregistrement
        # l'urgence entre aussi dans l'historique de soins du patient, sauf une simulation
        if not fiche.simulation:
            data.SOINS.append({"patient_id": fiche.patient_id, "date": date.today(),
                               "type": "URGENCE", "cout": 0.0,
                               "description": f"{fiche.alerte_message} → {fiche.intervention}"})
        return fiche_depuis(enregistrement)

    @strawberry.mutation(description="OUVERTE → PRISE_EN_CHARGE → CLOTUREE")
    def changer_statut_fiche(self, id: int, statut: StatutFiche) -> FicheUrgence:
        if id not in data.FICHES:
            raise ValueError(f"Fiche {id} introuvable")
        actuel = data.FICHES[id]["statut"]
        if STATUT_SUIVANT.get(actuel) != statut.value:  # écran pas à jour, double clic…
            raise ValueError(f"Fiche {id} : passage de {actuel} à {statut.value} impossible")
        data.FICHES[id]["statut"] = statut.value
        return fiche_depuis(data.FICHES[id])


schema = strawberry.Schema(query=Query, mutation=Mutation)

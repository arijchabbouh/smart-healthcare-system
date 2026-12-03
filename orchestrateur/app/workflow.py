"""Le processus métier d'urgence : gRPC → régulation SAMU 190 (simulée) → REST → SOAP → GraphQL.

Règle : la vie du patient d'abord. L'intervention part avant tout appel à la CNAM. Si la CNAM refuse ou est injoignable, on intervient quand même
et la fiche indique « à régulariser ».
Une consultation urgente n'est jamais fixée au lendemain : sans créneau dans les 4 heures,
la régulation oriente le patient vers les urgences le jour même.
Une seule intervention ouverte par patient : tant qu'elle dure, les alertes suivantes du capteur
y sont rattachées, sauf si une consultation doit devenir une ambulance (aggravation).
"""
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Optional

from . import clients, data, regulation
from .models import Etape, Workflow

TYPES_AMBULANCE = {"TACHYCARDIE", "BRADYCARDIE", "DETRESSE_RESPIRATOIRE", "CHUTE"}


# Type d'alerte → APCI liées : l'urgence est alors prise en charge à 100 %
APCI_LIEES: dict[str, set[str]] = {
    "TACHYCARDIE": {"Insuffisance cardiaque"},
    "BRADYCARDIE": {"Insuffisance cardiaque"},
    "DETRESSE_RESPIRATOIRE": {"Insuffisance respiratoire chronique"},
}

# Une intervention est « ouverte » jusqu'à la clôture de sa fiche par le médecin, au plus cette durée
DUREE_INTERVENTION_S = int(os.getenv("DUREE_INTERVENTION_S", "1800"))
_verrou = threading.Lock()  # plusieurs alertes peuvent arriver en même temps


def couvre(ouverte: Optional[tuple], wf: Workflow) -> bool:
    """L'intervention ouverte suffit-elle pour cette alerte ? (ni expirée, ni aggravation)"""
    if ouverte is None or time.monotonic() - ouverte[2] >= DUREE_INTERVENTION_S:
        return False
    return ouverte[1] == "AMBULANCE" or wf.intervention != "AMBULANCE"


def liberer_si_cloturee(wf: Workflow) -> None:
    """Le médecin a clôturé la fiche de l'intervention ouverte : la nouvelle alerte compte à part.

    Appel réseau fait hors du verrou, et seulement si l'alerte risque d'être rattachée.
    """
    ouverte = data.INTERVENTIONS.get(wf.patient_id)
    if not couvre(ouverte, wf):
        return
    precedent = data.WORKFLOWS[ouverte[0]]
    if precedent.fiche_id is None:  # fiche pas encore créée, ou création en échec
        return
    try:
        cloturee = clients.fiche_cloturee(precedent.fiche_id)
    except Exception as erreur:  # statut inconnu : on garde l'intervention ouverte
        logging.warning("Statut de la fiche %s inconnu : %s", precedent.fiche_id, erreur)
        return
    if cloturee:
        liberer(precedent)


def reserver(wf: Workflow) -> Optional[Workflow]:
    """Enregistre le workflow et réserve l'intervention du patient.

    Si une intervention couvre déjà l'alerte, l'y rattache et renvoie le workflow ouvert.
    """
    with _verrou:  # vérifier, réserver et enregistrer doit être atomique
        ouverte = data.INTERVENTIONS.get(wf.patient_id)
        if couvre(ouverte, wf):
            en_cours = data.WORKFLOWS[ouverte[0]]
            en_cours.alertes_suivantes.append(wf.alerte_message)
            return en_cours
        data.WORKFLOWS[wf.id] = wf
        data.INTERVENTIONS[wf.patient_id] = (wf.id, wf.intervention, time.monotonic())
        return None


def liberer(wf: Workflow) -> None:
    """Après un échec ou une clôture : la prochaine alerte déclenchera une intervention."""
    with _verrou:
        if data.INTERVENTIONS.get(wf.patient_id, ("",))[0] == wf.id:
            del data.INTERVENTIONS[wf.patient_id]


def choisir_intervention(type_alerte: str) -> str:
    return "AMBULANCE" if type_alerte in TYPES_AMBULANCE else "CONSULTATION_URGENTE"


def est_liee_apci(type_alerte: str, apci: Optional[str]) -> bool:
    return apci in APCI_LIEES.get(type_alerte, set())


def executer_etape(wf: Workflow, protocole: str, operation: str, fonction, *args):
    """Appelle un service, mesure la durée et enregistre l'étape. Renvoie (résultat ou None, étape)."""
    debut = time.perf_counter()
    try:
        resultat, statut, detail = fonction(*args), "OK", ""
    except Exception as erreur:  # n'importe quelle panne d'un service : on note et on continue
        resultat, statut, detail = None, "ECHEC", str(erreur)[:200] or type(erreur).__name__
    etape = Etape(numero=len(wf.etapes) + 1, protocole=protocole, operation=operation,
                  statut=statut, duree_ms=round((time.perf_counter() - debut) * 1000), detail=detail)
    wf.etapes.append(etape)
    return resultat, etape


def reguler(wf: Workflow, intervention: str, motif: str) -> None:
    """Étape « Régulation SAMU 190 (simulée) » : décision tracée avec son heure (locale)."""
    decision = regulation.reguler(intervention, motif)
    wf.regulations.append(decision)
    wf.intervention = intervention
    wf.etapes.append(Etape(numero=len(wf.etapes) + 1, protocole="SAMU 190",
                           operation="Régulation (simulée)", statut="OK", duree_ms=0,
                           detail=f"{decision.heure.astimezone():%H:%M:%S} : {decision.decision}"))


def executer_workflow(patient_id: str, type_alerte: str, valeur: float, message: str,
                      source: str) -> Workflow:
    debut = time.perf_counter()
    simulation = source == "SIMULATION"
    wf = Workflow(id=data.nouvel_id(), source=source, patient_id=patient_id,
                  alerte_type=type_alerte, alerte_message=message, valeur=valeur,
                  debut=datetime.now(timezone.utc), intervention=choisir_intervention(type_alerte))
    # Le workflow est visible tout de suite dans GET /workflows (statut EN_COURS)
    if simulation:
        data.WORKFLOWS[wf.id] = wf  # les simulations (formation) restent indépendantes
    else:
        liberer_si_cloturee(wf)
        en_cours = reserver(wf)
        if en_cours is not None:
            logging.info("Nouvelle alerte pour %s rattachée à %s (intervention déjà ouverte)",
                         patient_id, en_cours.id)
            return en_cours

    # 1. gRPC : l'alerte reçue (ou simulée)
    wf.etapes.append(Etape(numero=1, protocole="gRPC" if source == "CAPTEUR" else "HTTP",
                           operation="AbonnerAlertes" if source == "CAPTEUR" else "POST /workflows/simuler",
                           statut="OK", duree_ms=0, detail=message))

    # 2. Régulation SAMU 190 (simulée) : le médecin régulateur valide la demande
    reguler(wf, wf.intervention, message)

    # 3. REST : l'intervention d'abord, sans attendre la CNAM
    urgence, etape = executer_etape(wf, "REST", "POST /urgences", clients.declencher_urgence,
                                    patient_id, wf.intervention, message, simulation)
    if urgence is not None and urgence.get("aucun_creneau"):
        # pas de créneau dans les 4 heures : la régulation réoriente vers les urgences
        etape.statut, etape.detail = "REFUS", urgence["details"]
        reguler(wf, "ORIENTATION_URGENCES", message)
        urgence, etape = executer_etape(wf, "REST", "POST /urgences", clients.declencher_urgence,
                                        patient_id, wf.intervention, message, simulation)
    if urgence is not None:
        etape.detail = urgence["details"]
    else:
        liberer(wf)
    details_intervention = urgence["details"] if urgence else f"Échec de l'intervention : {etape.detail}"

    # 4. SOAP : antécédents certifiés
    historique, etape = executer_etape(wf, "SOAP", "consulterHistorique",
                                       clients.consulter_historique, patient_id)
    antecedents, apci = [], None
    if historique is not None:
        antecedents, apci = historique["antecedents"], historique["apci"]
        etape.detail = f"{len(antecedents)} antécédent(s)"

    # 5. SOAP : droits CNAM (l'intervention est déjà partie)
    droits, etape = executer_etape(wf, "SOAP", "verifierDroitsCNAM", clients.verifier_droits,
                                   patient_id, est_liee_apci(type_alerte, apci))
    if droits is None:
        droits_ouverts, taux, prise_en_charge = None, 0, "À régulariser : CNAM injoignable"
    elif not droits["droits_ouverts"]:
        etape.statut, etape.detail = "REFUS", droits["motif"]
        droits_ouverts, taux, prise_en_charge = False, 0, f"À régulariser : {droits['motif']}"
    else:
        etape.detail = droits["motif"]
        droits_ouverts, taux = True, droits["taux"]
        prise_en_charge = f"{taux} % : {droits['motif']}"
    wf.prise_en_charge = prise_en_charge

    # 6. GraphQL : fiche consolidée sur le tableau de bord
    fiche = {"patientId": patient_id, "workflowId": wf.id, "alerteType": type_alerte,
             "alerteMessage": message, "valeurMesuree": valeur, "droitsOuverts": droits_ouverts,
             "priseEnCharge": prise_en_charge, "tauxPriseEnCharge": taux,
             "antecedents": antecedents, "intervention": wf.intervention,
             "detailsIntervention": details_intervention, "simulation": simulation}
    resultat, etape = executer_etape(wf, "GraphQL", "creerFicheUrgence", clients.creer_fiche, fiche)
    if resultat is not None:
        wf.fiche_id = resultat["id"]
        etape.detail = f"Fiche n° {resultat['id']}"

    wf.statut = "TERMINE" if urgence is not None and resultat is not None else "ECHEC"
    wf.duree_ms = round((time.perf_counter() - debut) * 1000)
    logging.info("Workflow %s (%s, %s) : %s en %d ms", wf.id, patient_id, type_alerte,
                 wf.statut, wf.duree_ms)
    return wf

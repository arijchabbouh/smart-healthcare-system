"""Le processus métier d'urgence : gRPC → SOAP → REST → GraphQL.

Règle : la vie du patient d'abord. Si la CNAM refuse ou est injoignable, on intervient quand même
et la fiche indique « à régulariser ».
"""
import logging
import time
from datetime import datetime, timezone

from . import clients, data
from .models import Etape, Workflow

TYPES_AMBULANCE = {"TACHYCARDIE", "BRADYCARDIE", "DETRESSE_RESPIRATOIRE", "CHUTE"}


def choisir_intervention(type_alerte: str) -> str:
    return "AMBULANCE" if type_alerte in TYPES_AMBULANCE else "CONSULTATION_URGENTE"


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


def executer_workflow(patient_id: str, type_alerte: str, valeur: float, message: str,
                      source: str) -> Workflow:
    debut = time.perf_counter()
    wf = Workflow(id=data.nouvel_id(), source=source, patient_id=patient_id,
                  alerte_type=type_alerte, alerte_message=message, valeur=valeur,
                  debut=datetime.now(timezone.utc))
    data.WORKFLOWS[wf.id] = wf  # visible tout de suite dans GET /workflows (statut EN_COURS)

    # 1. gRPC : l'alerte reçue (ou simulée)
    wf.etapes.append(Etape(numero=1, protocole="gRPC" if source == "CAPTEUR" else "HTTP",
                           operation="AbonnerAlertes" if source == "CAPTEUR" else "POST /workflows/simuler",
                           statut="OK", duree_ms=0, detail=message))

    # 2. SOAP : antécédents certifiés
    antecedents, etape = executer_etape(wf, "SOAP", "consulterHistorique",
                                        clients.consulter_historique, patient_id)
    if antecedents is not None:
        etape.detail = f"{len(antecedents)} antécédent(s)"

    # 3. SOAP : droits CNAM (un refus ou une panne n'arrête pas l'intervention)
    droits, etape = executer_etape(wf, "SOAP", "verifierDroitsCNAM", clients.verifier_droits, patient_id)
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

    # 4. REST : ambulance ou consultation urgente
    wf.intervention = choisir_intervention(type_alerte)
    urgence, etape = executer_etape(wf, "REST", "POST /urgences", clients.declencher_urgence,
                                    patient_id, wf.intervention, message)
    if urgence is not None:
        etape.detail = urgence["details"]
    details_intervention = urgence["details"] if urgence else f"Échec de l'intervention : {etape.detail}"

    # 5. GraphQL : fiche consolidée sur le tableau de bord
    fiche = {"patientId": patient_id, "workflowId": wf.id, "alerteType": type_alerte,
             "alerteMessage": message, "valeurMesuree": valeur, "droitsOuverts": droits_ouverts,
             "priseEnCharge": prise_en_charge, "tauxPriseEnCharge": taux,
             "antecedents": antecedents or [], "intervention": wf.intervention,
             "detailsIntervention": details_intervention}
    resultat, etape = executer_etape(wf, "GraphQL", "creerFicheUrgence", clients.creer_fiche, fiche)
    if resultat is not None:
        wf.fiche_id = resultat["id"]
        etape.detail = f"Fiche n° {resultat['id']}"

    wf.statut = "TERMINE" if urgence is not None and resultat is not None else "ECHEC"
    wf.duree_ms = round((time.perf_counter() - debut) * 1000)
    logging.info("Workflow %s (%s, %s) : %s en %d ms", wf.id, patient_id, type_alerte,
                 wf.statut, wf.duree_ms)
    return wf

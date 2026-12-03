import os
import pathlib
import subprocess
import sys
import time
from datetime import datetime, timezone

import pytest

from app import data, ecouteur, workflow
from app.generated import telemetrie_pb2 as pb2


def simuler(client, type_alerte="TACHYCARDIE", patient="P001"):
    r = client.post("/workflows/simuler",
                    json={"patient_id": patient, "type_alerte": type_alerte, "valeur": 168})
    assert r.status_code == 201
    return r.json()


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_workflow_complet_tachycardie(client, services):
    wf = simuler(client)
    assert wf["statut"] == "TERMINE" and wf["intervention"] == "AMBULANCE"
    assert [e["operation"] for e in wf["etapes"]] == [
        "POST /workflows/simuler", "Régulation (simulée)", "POST /urgences", "consulterHistorique",
        "verifierDroitsCNAM", "creerFicheUrgence"]
    assert all(e["statut"] == "OK" for e in wf["etapes"])
    fiche = services.fiches[0]
    assert fiche["tauxPriseEnCharge"] == 100 and fiche["antecedents"] == ["Insuffisance cardiaque (2019)"]


def test_hypertension_consultation_urgente(client, services):
    assert simuler(client, "HYPERTENSION")["intervention"] == "CONSULTATION_URGENTE"
    assert services.urgences == [("P001", "CONSULTATION_URGENTE")]


def test_droits_refuses_on_intervient_quand_meme(client, services):
    services.droits = {"droits_ouverts": False, "taux": 0, "motif": "Droits expirés depuis le 30/06/2026"}
    wf = simuler(client, "DETRESSE_RESPIRATOIRE", "P005")
    assert wf["statut"] == "TERMINE" and wf["etapes"][4]["statut"] == "REFUS"
    assert services.urgences == [("P005", "AMBULANCE")]
    assert services.fiches[0]["priseEnCharge"].startswith("À régulariser")
    assert services.fiches[0]["droitsOuverts"] is False


def test_soap_en_panne_on_intervient_quand_meme(client, services):
    services.soap_en_panne = True
    wf = simuler(client)
    assert wf["statut"] == "TERMINE"
    assert [e["statut"] for e in wf["etapes"]] == ["OK", "OK", "OK", "ECHEC", "ECHEC", "OK"]
    assert services.fiches[0]["priseEnCharge"] == "À régulariser : CNAM injoignable"
    assert services.fiches[0]["droitsOuverts"] is None


def test_rest_en_panne_workflow_en_echec(client, services):
    services.rest_en_panne = True
    wf = simuler(client)
    assert wf["statut"] == "ECHEC" and wf["etapes"][2]["statut"] == "ECHEC"
    assert "Échec" in services.fiches[0]["detailsIntervention"]  # le médecin est quand même prévenu


def test_historique_des_workflows(client):
    premier, second = simuler(client), simuler(client, "CHUTE")
    ids = [w["id"] for w in client.get("/workflows").json()]
    assert ids == [second["id"], premier["id"]]  # le plus récent d'abord
    assert client.get(f"/workflows/{premier['id']}").json()["alerte_type"] == "TACHYCARDIE"
    assert client.get("/workflows/WF-9999").status_code == 404


def test_validation_demande(client):
    r = client.post("/workflows/simuler", json={"patient_id": "X", "type_alerte": "GRIPPE", "valeur": 1})
    assert r.status_code == 422


def test_alerte_grpc_declenche_le_workflow(client, services):
    alerte = pb2.Alerte(id="A00001", patient_id="P003", type=pb2.CHUTE, niveau=pb2.CRITIQUE,
                        valeur=1, message="CHUTE détectée par l'accéléromètre")
    ecouteur.traiter_alerte(alerte)
    [wf] = data.WORKFLOWS.values()
    assert (wf.source, wf.alerte_type, wf.etapes[0].protocole) == ("CAPTEUR", "CHUTE", "gRPC")
    assert services.urgences == [("P003", "AMBULANCE")]


# ---------- Une seule intervention ouverte par patient ----------
def alerte_capteur(type_=pb2.TACHYCARDIE, patient="P001", message="TACHYCARDIE : 168 bpm"):
    ecouteur.traiter_alerte(pb2.Alerte(id="A1", patient_id=patient, type=type_,
                                       niveau=pb2.CRITIQUE, valeur=168, message=message))


def test_une_seule_intervention_par_patient(client, services):
    alerte_capteur()
    alerte_capteur(message="TACHYCARDIE : 172 bpm")  # l'anomalie dure : nouvelle alerte
    assert services.urgences == [("P001", "AMBULANCE")]  # une seule ambulance
    [wf] = client.get("/workflows").json()
    assert wf["alertes_suivantes"] == ["TACHYCARDIE : 172 bpm"]


def test_autre_patient_a_sa_propre_intervention(client, services):
    alerte_capteur()
    alerte_capteur(patient="P003")
    assert services.urgences == [("P001", "AMBULANCE"), ("P003", "AMBULANCE")]


def test_aggravation_consultation_vers_ambulance(client, services):
    alerte_capteur(pb2.FIEVRE)
    alerte_capteur(pb2.DETRESSE_RESPIRATOIRE)  # la consultation ne doit pas bloquer l'ambulance
    alerte_capteur(pb2.FIEVRE)                 # couverte par l'ambulance
    assert services.urgences == [("P001", "CONSULTATION_URGENTE"), ("P001", "AMBULANCE")]


def test_intervention_en_echec_peut_etre_relancee(client, services):
    services.rest_en_panne = True
    alerte_capteur()
    services.rest_en_panne = False
    alerte_capteur()
    assert services.urgences == [("P001", "AMBULANCE")]


def test_intervention_expiree(client, services, monkeypatch):
    alerte_capteur()
    plus_tard = time.monotonic() + workflow.DUREE_INTERVENTION_S + 1
    monkeypatch.setattr(workflow.time, "monotonic", lambda: plus_tard)
    alerte_capteur()
    assert len(services.urgences) == 2


def test_simulation_independante(client, services):
    alerte_capteur()
    simuler(client)
    alerte_capteur()
    assert len(services.urgences) == 2  # 1 capteur + 1 simulation


# ---------- APCI liée au type d'alerte ----------
@pytest.mark.parametrize("type_alerte, apci, lie, taux", [
    ("TACHYCARDIE", "Insuffisance cardiaque", True, 100),
    ("BRADYCARDIE", "Insuffisance cardiaque", True, 100),
    ("CHUTE", "Insuffisance cardiaque", False, 80),
    ("DETRESSE_RESPIRATOIRE", "Insuffisance cardiaque", False, 80),
    ("DETRESSE_RESPIRATOIRE", "Insuffisance respiratoire chronique", True, 100),
    ("TACHYCARDIE", "Diabète type 2", False, 80),
    ("TACHYCARDIE", None, False, 80),
])
def test_apci_liee_au_type_d_alerte(client, services, type_alerte, apci, lie, taux):
    services.apci = apci
    simuler(client, type_alerte)
    assert services.lie_apci == [lie]
    assert services.fiches[0]["tauxPriseEnCharge"] == taux


# ---------- Clôture de la fiche par le médecin ----------
def test_fiche_cloturee_libere_l_intervention(client, services):
    alerte_capteur()
    alerte_capteur()  # fiche ouverte : rattachée
    assert len(services.urgences) == 1
    services.cloturees.add(1)
    alerte_capteur()  # fiche clôturée : nouvelle intervention
    alerte_capteur()  # rattachée à la deuxième
    assert len(services.urgences) == 2
    second, premier = client.get("/workflows").json()
    assert len(premier["alertes_suivantes"]) == len(second["alertes_suivantes"]) == 1


def test_cloture_d_un_autre_patient_sans_effet(client, services):
    alerte_capteur()
    alerte_capteur(patient="P003")
    services.cloturees.add(2)  # fiche de P003
    alerte_capteur()
    assert services.urgences.count(("P001", "AMBULANCE")) == 1


def test_cloture_d_une_simulation_sans_effet(client, services):
    alerte_capteur()           # fiche 1
    simuler(client)            # fiche 2
    services.cloturees.add(2)
    alerte_capteur()
    assert len(services.urgences) == 2  # 1 capteur + 1 simulation


def test_graphql_en_panne_intervention_reste_ouverte(client, services):
    alerte_capteur()
    services.graphql_en_panne = True
    alerte_capteur()
    assert len(services.urgences) == 1


def test_simulation_transmise_au_rest_et_a_la_fiche(client, services):
    alerte_capteur()
    simuler(client)
    assert services.simulations == [False, True]
    assert [f["simulation"] for f in services.fiches] == [False, True]


@pytest.mark.parametrize("valeur", [None, "", "   "])
def test_demarrage_refuse_sans_secret(valeur):
    env = {k: v for k, v in os.environ.items() if k != "SOAP_PASSWORD"}
    if valeur is not None:
        env["SOAP_PASSWORD"] = valeur
    r = subprocess.run([sys.executable, "-c", "import app.main"], env=env, capture_output=True,
                       cwd=pathlib.Path(__file__).parents[1])
    assert r.returncode != 0 and b"SOAP_PASSWORD manquant" in r.stderr


# ---------- Régulation SAMU 190 (simulée) ----------
def test_regulation_avant_l_intervention(client, services):
    avant = datetime.now(timezone.utc)
    wf = simuler(client)
    etape = wf["etapes"][1]
    assert (etape["protocole"], etape["operation"], etape["statut"]) == ("SAMU 190", "Régulation (simulée)", "OK")
    [decision] = wf["regulations"]
    assert avant <= datetime.fromisoformat(decision["heure"].replace("Z", "+00:00")) <= datetime.now(timezone.utc)
    assert "simulée" in decision["regulateur"] and decision["intervention"] == "AMBULANCE"
    assert decision["decision"] in etape["detail"]
    assert [e["protocole"] for e in wf["etapes"]][:3] == ["HTTP", "SAMU 190", "REST"]


def test_regulation_d_une_consultation(client, services):
    wf = simuler(client, "HYPERTENSION")
    assert [r["intervention"] for r in wf["regulations"]] == ["CONSULTATION_URGENTE"]
    assert "4 heures" in wf["regulations"][0]["decision"]


# ---------- Pas de créneau dans les 4 heures : orientation vers les urgences ----------
def test_sans_creneau_orientation_vers_les_urgences(client, services):
    services.creneau_urgent_libre = False
    wf = simuler(client, "HYPERTENSION")
    assert [(e["operation"], e["statut"]) for e in wf["etapes"]][1:5] == [
        ("Régulation (simulée)", "OK"), ("POST /urgences", "REFUS"),
        ("Régulation (simulée)", "OK"), ("POST /urgences", "OK")]
    assert wf["intervention"] == "ORIENTATION_URGENCES" and wf["statut"] == "TERMINE"
    assert [r["intervention"] for r in wf["regulations"]] == ["CONSULTATION_URGENTE", "ORIENTATION_URGENCES"]
    assert services.urgences == [("P001", "ORIENTATION_URGENCES")]  # aucun rendez-vous lointain
    assert services.fiches[0]["intervention"] == "ORIENTATION_URGENCES"


def test_ambulance_jamais_reorientee(client, services):
    services.creneau_urgent_libre = False
    wf = simuler(client, "TACHYCARDIE")
    assert wf["intervention"] == "AMBULANCE" and len(wf["regulations"]) == 1

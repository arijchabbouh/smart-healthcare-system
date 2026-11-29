from app import data, ecouteur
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
        "POST /workflows/simuler", "consulterHistorique", "verifierDroitsCNAM",
        "POST /urgences", "creerFicheUrgence"]
    assert all(e["statut"] == "OK" for e in wf["etapes"])
    fiche = services.fiches[0]
    assert fiche["tauxPriseEnCharge"] == 100 and fiche["antecedents"] == ["Insuffisance cardiaque (2019)"]


def test_hypertension_consultation_urgente(client, services):
    assert simuler(client, "HYPERTENSION")["intervention"] == "CONSULTATION_URGENTE"
    assert services.urgences == [("P001", "CONSULTATION_URGENTE")]


def test_droits_refuses_on_intervient_quand_meme(client, services):
    services.droits = {"droits_ouverts": False, "taux": 0, "motif": "Droits expirés depuis le 30/06/2026"}
    wf = simuler(client, "DETRESSE_RESPIRATOIRE", "P005")
    assert wf["statut"] == "TERMINE" and wf["etapes"][2]["statut"] == "REFUS"
    assert services.urgences == [("P005", "AMBULANCE")]
    assert services.fiches[0]["priseEnCharge"].startswith("À régulariser")
    assert services.fiches[0]["droitsOuverts"] is False


def test_soap_en_panne_on_intervient_quand_meme(client, services):
    services.soap_en_panne = True
    wf = simuler(client)
    assert wf["statut"] == "TERMINE"
    assert [e["statut"] for e in wf["etapes"]] == ["OK", "ECHEC", "ECHEC", "OK", "OK"]
    assert services.fiches[0]["priseEnCharge"] == "À régulariser : CNAM injoignable"
    assert services.fiches[0]["droitsOuverts"] is None


def test_rest_en_panne_workflow_en_echec(client, services):
    services.rest_en_panne = True
    wf = simuler(client)
    assert wf["statut"] == "ECHEC" and wf["etapes"][3]["statut"] == "ECHEC"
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

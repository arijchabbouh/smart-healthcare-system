"""Tests de bout en bout : la plateforme doit être lancée (docker compose up --build -d).

    pip install -r tests/requirements.txt
    pytest tests/test_e2e.py -v

Tout passe par la gateway (http://localhost:8080), comme pour le client web.
"""
import os
import time

import httpx
import pytest

GATEWAY = os.getenv("GATEWAY_URL", "http://localhost:8080")

ENVELOPPE = """<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"
  xmlns:cnam="http://cnam.sante.tn/dpi"><soapenv:Body><cnam:verifierDroitsCNAM>
  <cnam:identifiantPatient>P001</cnam:identifiantPatient><cnam:lettreCle>CS</cnam:lettreCle>
  <cnam:coefficient>1</cnam:coefficient></cnam:verifierDroitsCNAM></soapenv:Body></soapenv:Envelope>"""


@pytest.fixture(scope="session")
def api():
    with httpx.Client(base_url=GATEWAY, timeout=15) as client:
        yield client


def jeton(api, nom, mot_de_passe):
    r = api.post("/auth/login", json={"username": nom, "password": mot_de_passe})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def medecin(api):
    return jeton(api, "medecin", "medecin123")


@pytest.fixture(scope="session")
def patient(api):
    return jeton(api, "P001", "patient123")


def test_sante_de_tous_les_services(api):
    services = api.get("/health").json()["services"]
    assert services == {"rest-portail": "ok", "soap-cnam": "ok", "graphql-dashboard": "ok",
                        "orchestrateur": "ok", "grpc-telemetrie": "ok"}


def test_rest_patient_et_rendez_vous(api, patient):
    assert api.get("/api/rest/patients/P001", headers=patient).json()["nom"] == "Ben Salah"
    creneau = api.get("/api/rest/creneaux", params={"specialite": "cardiologie"}, headers=patient).json()[0]
    r = api.post("/api/rest/rendez-vous", headers=patient,
                 json={"patient_id": "P001", "creneau_id": creneau["id"], "motif": "Contrôle e2e"})
    assert r.status_code == 201
    assert api.delete(f"/api/rest/rendez-vous/{r.json()['id']}", headers=patient).status_code == 204


def test_soap_via_gateway_avec_ws_security(api, medecin):
    r = api.post("/api/soap", content=ENVELOPPE, headers={**medecin, "Content-Type": "text/xml"})
    assert r.status_code == 200
    assert "<tns:tauxPriseEnCharge>100</tns:tauxPriseEnCharge>" in r.text  # P001 : APCI
    assert "definitions" in api.get("/api/soap?wsdl", headers=medecin).text


def test_telemetrie_le_capteur_envoie_des_mesures(api, medecin):
    mesures = api.get("/api/telemetrie/P002/mesures", headers=medecin).json()
    assert mesures and mesures[0]["patient_id"] == "P002"
    r = api.post("/api/graphql", headers=medecin,
                 json={"query": '{ patient(id: "P002") { dernieresConstantes(limite: 1) { spo2 } } }'})
    assert len(r.json()["data"]["patient"]["dernieresConstantes"]) == 1  # GraphQL → gRPC


def test_controle_d_acces(api, patient):
    assert api.get("/api/rest/patients/P001").status_code == 401
    assert api.get("/api/rest/patients/P002", headers=patient).status_code == 403
    assert api.post("/api/graphql", headers=patient, json={"query": "{ statistiques { fichesTotal } }"}).status_code == 403


def test_workflow_complet_droits_expires(api, medecin):
    """P005 : droits CNAM expirés → refus SOAP, mais ambulance envoyée et fiche « à régulariser »."""
    r = api.post("/api/orchestrateur/workflows/simuler", headers=medecin,
                 json={"patient_id": "P005", "type_alerte": "DETRESSE_RESPIRATOIRE", "valeur": 83})
    wf = r.json()
    assert r.status_code == 201 and wf["statut"] == "TERMINE" and wf["intervention"] == "AMBULANCE"
    assert [e["statut"] for e in wf["etapes"]] == ["OK", "OK", "REFUS", "OK", "OK"]

    fiche = api.post("/api/graphql", headers=medecin, json={"query": f"""
        {{ ficheUrgence(id: {wf['fiche_id']}) {{ workflowId priseEnCharge droitsOuverts }} }}"""}).json()
    assert fiche["data"]["ficheUrgence"]["workflowId"] == wf["id"]
    assert fiche["data"]["ficheUrgence"]["priseEnCharge"].startswith("À régulariser")
    urgences = api.get("/api/rest/urgences", headers=medecin).json()
    assert any(u["patient_id"] == "P005" and u["type"] == "AMBULANCE" for u in urgences)


def test_alerte_reelle_du_capteur(api, medecin):
    """Le capteur déclenche une tachycardie de P001 30 s après son démarrage (attente max. 90 s)."""
    fin = time.time() + 90
    while time.time() < fin:
        workflows = api.get("/api/orchestrateur/workflows", headers=medecin).json()
        capteur = [w for w in workflows if w["source"] == "CAPTEUR" and w["patient_id"] == "P001"]
        if capteur:
            wf = capteur[-1]
            assert wf["alerte_type"] == "TACHYCARDIE" and wf["statut"] == "TERMINE"
            assert wf["etapes"][0]["protocole"] == "gRPC"
            return
        time.sleep(3)
    pytest.fail("Aucun workflow déclenché par le capteur en 90 s")

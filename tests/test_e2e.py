"""Tests de bout en bout : la plateforme doit être lancée (docker compose up --build -d).

    pip install -r tests/requirements.txt
    pytest tests/test_e2e.py -v

Tout passe par la gateway (http://localhost:8080), comme pour le client web.
"""
import os
import time
import uuid

import httpx
import pytest

GATEWAY = os.getenv("GATEWAY_URL", "http://localhost:8080")

ENVELOPPE = """<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"
  xmlns:cnam="http://cnam.sante.tn/dpi"><soapenv:Body><cnam:verifierDroitsCNAM>
  <cnam:identifiantPatient>P001</cnam:identifiantPatient><cnam:lettreCle>CS</cnam:lettreCle>
  <cnam:coefficient>1</cnam:coefficient><cnam:lieAPCI>true</cnam:lieAPCI>
  </cnam:verifierDroitsCNAM></soapenv:Body></soapenv:Envelope>"""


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
    assert "<tns:tauxPriseEnCharge>100</tns:tauxPriseEnCharge>" in r.text  # P001 : acte lié à l'APCI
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


def test_chemin_avec_points_refuse(api, patient):
    for fin in ("P002", "P002/ordonnances", "%2e%2e/urgences"):
        r = api.get(f"/api/rest/patients/P001/%2e%2e/{fin}", headers=patient)
        assert r.status_code == 400


def test_admin_des_nombres_rien_de_medical(api):
    admin = jeton(api, "admin", "admin123")
    stats = api.get("/api/admin/statistiques", headers=admin).json()
    assert stats["medecins"] == 5 and all(isinstance(n, int) for n in stats.values())
    for chemin in ("/api/rest/patients/P002", "/api/orchestrateur/workflows", "/api/telemetrie/alertes"):
        assert api.get(chemin, headers=admin).status_code == 403
    assert api.post("/api/graphql", headers=admin, json={"query": "{ patients { nom } }"}).status_code == 403


def test_workflow_complet_droits_expires(api, medecin):
    """P005 : droits CNAM expirés → refus SOAP, mais ambulance envoyée et fiche « à régulariser »."""
    r = api.post("/api/orchestrateur/workflows/simuler", headers=medecin,
                 json={"patient_id": "P005", "type_alerte": "DETRESSE_RESPIRATOIRE", "valeur": 83})
    wf = r.json()
    assert r.status_code == 201 and wf["statut"] == "TERMINE" and wf["intervention"] == "AMBULANCE"
    assert [e["statut"] for e in wf["etapes"]] == ["OK", "OK", "OK", "OK", "REFUS", "OK"]
    assert [e["protocole"] for e in wf["etapes"]] == ["HTTP", "SAMU 190", "REST", "SOAP", "SOAP", "GraphQL"]

    fiche = api.post("/api/graphql", headers=medecin, json={"query": f"""
        {{ ficheUrgence(id: {wf['fiche_id']}) {{ workflowId priseEnCharge droitsOuverts }} }}"""}).json()
    assert fiche["data"]["ficheUrgence"]["workflowId"] == wf["id"]
    assert fiche["data"]["ficheUrgence"]["priseEnCharge"].startswith("À régulariser")
    urgences = api.get("/api/rest/urgences?simulation=true", headers=medecin).json()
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


@pytest.mark.parametrize("type_alerte, debut", [("TACHYCARDIE", "100 %"), ("CHUTE", "70 %")])
def test_urgence_apci(api, medecin, type_alerte, debut):
    """P001 (insuffisance cardiaque, filière publique) : 100 % seulement si l'alerte est liée."""
    wf = api.post("/api/orchestrateur/workflows/simuler", headers=medecin,
                  json={"patient_id": "P001", "type_alerte": type_alerte, "valeur": 168}).json()
    assert wf["prise_en_charge"].startswith(debut)


def test_admin_ajoute_et_retire_un_medecin(api, medecin):
    admin = jeton(api, "admin", "admin123")
    corps = {"nom": "Dr. Test e2e", "specialite": "geriatrie"}
    assert api.post("/api/rest/medecins", headers=medecin, json=corps).status_code == 403
    r = api.post("/api/rest/medecins", headers=admin, json=corps)
    assert r.status_code == 201
    assert api.post("/api/rest/medecins", headers=admin,
                    json={**corps, "specialite": "astrologie"}).status_code == 422
    for attendu in (204, 404):
        assert api.delete(f"/api/rest/medecins/{r.json()['id']}", headers=admin).status_code == attendu


def test_patient_ne_peut_pas_annuler_un_rdv_d_urgence(api, patient, medecin):
    urgence = api.post("/api/rest/urgences", headers=medecin,  # une vraie : une simulation ne réserve rien
                       json={"patient_id": "P001", "type": "CONSULTATION_URGENTE",
                             "motif": "HYPERTENSION e2e"}).json()
    rdv = api.get(f"/api/rest/rendez-vous/{urgence['rendez_vous_id']}", headers=patient).json()
    assert rdv["urgence"] is True
    chemin = f"/api/rest/rendez-vous/{rdv['id']}"
    assert api.delete(chemin, headers=patient).status_code == 403
    libre = api.get("/api/rest/creneaux", headers=patient).json()[0]["id"]
    assert api.put(chemin, headers=patient, json={"creneau_id": libre}).status_code == 403
    assert api.get(chemin, headers=patient).json()["statut"] == "CONFIRME"
    assert api.delete(chemin, headers=medecin).status_code == 204  # le médecin, lui, peut


def test_patient_annule_son_rdv_au_motif_urgence(api, patient):
    creneau = api.get("/api/rest/creneaux", headers=patient).json()[0]["id"]
    rdv = api.post("/api/rest/rendez-vous", headers=patient, json={
        "patient_id": "P001", "creneau_id": creneau, "motif": "URGENCE : test", "urgence": True}).json()
    assert rdv["urgence"] is False
    assert api.delete(f"/api/rest/rendez-vous/{rdv['id']}", headers=patient).status_code == 204


def test_suivi_d_une_fiche_de_simulation(api, medecin):
    wf = api.post("/api/orchestrateur/workflows/simuler", headers=medecin,
                  json={"patient_id": "P004", "type_alerte": "CHUTE", "valeur": 1}).json()
    assert wf["source"] == "SIMULATION"

    def gql(requete):
        return api.post("/api/graphql", headers=medecin, json={"query": requete}).json()

    fiche = gql(f"{{ ficheUrgence(id: {wf['fiche_id']}) {{ simulation statut }} }}")["data"]["ficheUrgence"]
    assert fiche == {"simulation": True, "statut": "OUVERTE"}
    for statut in ("PRISE_EN_CHARGE", "CLOTUREE"):
        r = gql(f"mutation {{ changerStatutFiche(id: {wf['fiche_id']}, statut: {statut}) {{ statut }} }}")
        assert r["data"]["changerStatutFiche"]["statut"] == statut
    r = gql(f"mutation {{ changerStatutFiche(id: {wf['fiche_id']}, statut: PRISE_EN_CHARGE) {{ statut }} }}")
    assert "impossible" in r["errors"][0]["message"]  # une fiche clôturée ne se rouvre pas


def test_simulation_sans_effet_reel(api, medecin):
    """Ni créneau, ni rendez-vous, ni urgence réelle, ni historique de soins, ni statistiques."""
    admin = jeton(api, "admin", "admin123")

    def etat():
        soins = api.post("/api/graphql", headers=medecin, json={
            "query": '{ patient(id: "P002") { resumeSoins { cle nombre } historiqueSoins { type } } }'}).json()
        urgences = api.get("/api/rest/urgences", headers=medecin).json()
        stats = api.get("/api/admin/statistiques", headers=admin).json()
        capteur = [w for w in api.get("/api/orchestrateur/workflows", headers=medecin).json()
                   if w["source"] == "CAPTEUR"]
        assert stats["workflows_urgence"] == len(capteur)  # les simulations ne comptent pas
        return (soins["data"], [u for u in urgences if u["patient_id"] == "P002"],
                stats["creneaux_libres"], stats["rendez_vous_confirmes"])

    avant = etat()
    for type_alerte in ("HYPERTENSION", "TACHYCARDIE"):  # consultation, puis ambulance
        wf = api.post("/api/orchestrateur/workflows/simuler", headers=medecin,
                      json={"patient_id": "P002", "type_alerte": type_alerte, "valeur": 190}).json()
        assert wf["statut"] == "TERMINE"
        assert wf["etapes"][2]["detail"] == "SIMULATION : aucune intervention réelle"
    assert etat() == avant


def test_limite_de_connexion(api):
    nom = f"e2e-{uuid.uuid4().hex[:8]}"  # identifiant inventé : ne bloque aucun vrai compte
    codes = [api.post("/auth/login", json={"username": nom, "password": "x"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_journal_d_acces(api, medecin, patient):
    admin = jeton(api, "admin", "admin123")
    trace = f"e2e-{uuid.uuid4().hex[:8]}"

    def suivi(entete, methode, chemin, **options):
        return api.request(methode, chemin, headers={**entete, "X-Request-ID": trace}, **options).status_code

    assert suivi(medecin, "GET", "/api/rest/patients/P003") == 200
    assert suivi(patient, "GET", "/api/rest/patients/P003") == 403
    assert suivi(medecin, "POST", "/api/graphql", json={"query": "{ patients { nom } }"}) == 200
    assert suivi(medecin, "POST", "/api/soap", content=ENVELOPPE) == 200

    r = api.get("/api/admin/journal", params={"limite": 500}, headers=admin)
    lignes = [l for l in r.json() if l["request_id"] == trace][::-1]
    assert [(l["identifiant"], l["code"], l["patients"]) for l in lignes] == [
        ("medecin", 200, ["P003"]), ("P001", 403, ["P003"]),
        ("medecin", 200, ["P001", "P002", "P003", "P004", "P005"]), ("medecin", 200, ["P001"])]
    assert "Trabelsi" not in r.text and "BPCO" not in r.text  # ni nom, ni contenu médical

    filtre = api.get("/api/admin/journal", params={"patient_id": "P003", "identifiant": "P001"}, headers=admin)
    assert all(l["identifiant"] == "P001" and "P003" in l["patients"] for l in filtre.json()) and filtre.json()
    for entete in (medecin, patient):
        assert api.get("/api/admin/journal", headers=entete).status_code == 403
    assert api.delete("/api/admin/journal", headers=admin).status_code == 405


def test_regulation_samu_et_textes_honnetes(api, medecin):
    urgence = api.post("/api/rest/urgences", headers=medecin, json={
        "patient_id": "P002", "type": "AMBULANCE", "motif": "Test e2e"}).json()
    assert urgence["details"].startswith("Demande transmise au SAMU 190 (simulé)")
    wf = api.post("/api/orchestrateur/workflows/simuler", headers=medecin,
                  json={"patient_id": "P002", "type_alerte": "TACHYCARDIE", "valeur": 170}).json()
    assert wf["etapes"][1]["protocole"] == "SAMU 190" and wf["regulations"][0]["intervention"] == "AMBULANCE"
    assert "dépêch" not in str(wf) and "dépêch" not in str(urgence)


def test_consultation_urgente_jamais_le_lendemain(api, medecin):
    """Tous les créneaux d'urgence des 4 prochaines heures pris → orientation vers les urgences."""
    rdvs = []
    try:
        for _ in range(10):
            r = api.post("/api/rest/urgences", headers=medecin, json={
                "patient_id": "P004", "type": "CONSULTATION_URGENTE", "motif": "Test e2e"})
            if r.status_code == 409:
                break
            rdvs.append(r.json()["rendez_vous_id"])
        assert r.status_code == 409 and 1 <= len(rdvs) <= 4
        wf = api.post("/api/orchestrateur/workflows/simuler", headers=medecin,
                      json={"patient_id": "P004", "type_alerte": "HYPERTENSION", "valeur": 195}).json()
        assert wf["intervention"] == "ORIENTATION_URGENCES" and wf["statut"] == "TERMINE"
        assert [r["intervention"] for r in wf["regulations"]] == ["CONSULTATION_URGENTE", "ORIENTATION_URGENCES"]
    finally:
        for rdv_id in rdvs:  # libère les créneaux pour les autres tests
            api.delete(f"/api/rest/rendez-vous/{rdv_id}", headers=medecin)


def test_dossier_patient_complet_et_consentement(api, patient):
    p = api.get("/api/rest/patients/P001", headers=patient).json()
    assert p["contact_urgence"]["lien"] == "épouse" and p["medecin_famille"] == "M05"
    r = api.put("/api/rest/patients/P001/consentements/partage_dossier", headers=patient, json={"accorde": False})
    assert r.status_code == 200
    try:
        export = api.get("/api/rest/patients/P001/export", headers=patient).json()
        actuels = {c["type"]: c["accorde"] for c in export["consentements"]["actuels"]}
        assert actuels["partage_dossier"] is False
    finally:
        api.put("/api/rest/patients/P001/consentements/partage_dossier", headers=patient, json={"accorde": True})
    assert api.get("/api/rest/patients/P002/export", headers=patient).status_code == 403

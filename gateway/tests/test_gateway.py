import httpx
import jwt
import pytest

from app import acces, relais
from app.securite import JWT_SECRET

ENVELOPPE = b"""<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"
  xmlns:cnam="http://cnam.sante.tn/dpi"><soapenv:Body><cnam:verifierDroitsCNAM>
  <cnam:identifiantPatient>P001</cnam:identifiantPatient></cnam:verifierDroitsCNAM>
  </soapenv:Body></soapenv:Envelope>"""


def test_login_renvoie_un_jwt_avec_le_role(client):
    r = client.post("/auth/login", json={"username": "P001", "password": "patient123"})
    assert r.status_code == 200
    contenu = jwt.decode(r.json()["access_token"], JWT_SECRET, algorithms=["HS256"])
    assert contenu["role"] == "PATIENT" and contenu["patient_id"] == "P001"
    assert contenu["exp"] - contenu["iat"] == 2 * 3600  # valable 2 h


def test_login_mauvais_mot_de_passe(client):
    assert client.post("/auth/login", json={"username": "admin", "password": "x"}).status_code == 401


def test_401_sans_jeton_ou_jeton_invalide(client):
    assert client.get("/api/rest/medecins").status_code == 401
    faux = {"Authorization": "Bearer abc.def.ghi"}
    assert client.get("/api/rest/medecins", headers=faux).status_code == 401
    signe_ailleurs = jwt.encode({"sub": "pirate", "role": "ADMIN"}, "autre-secret", algorithm="HS256")
    assert client.get("/api/rest/medecins",
                      headers={"Authorization": f"Bearer {signe_ailleurs}"}).status_code == 401


def test_patient_seulement_rest(client, entetes):
    patient = entetes("P001")
    assert client.post("/api/graphql", json={"query": "{ statistiques { fichesTotal } }"},
                       headers=patient).status_code == 403
    assert client.post("/api/soap", content=ENVELOPPE, headers=patient).status_code == 403
    assert client.get("/api/telemetrie/P001/mesures", headers=patient).status_code == 403
    assert client.get("/api/orchestrateur/workflows", headers=patient).status_code == 403


def test_patient_seulement_ses_donnees(client, entetes):
    patient = entetes("P001")
    assert client.get("/api/rest/patients/P001", headers=patient).status_code == 200
    assert client.get("/api/rest/patients/P002", headers=patient).status_code == 403
    assert client.get("/api/rest/patients/P002/ordonnances", headers=patient).status_code == 403
    assert client.get("/api/rest/urgences", headers=patient).status_code == 403
    assert client.get("/api/rest/rendez-vous/1", headers=patient).status_code == 200
    assert client.get("/api/rest/rendez-vous/2", headers=patient).status_code == 403
    assert client.post("/api/rest/rendez-vous", headers=patient,
                       json={"patient_id": "P002", "creneau_id": 1, "motif": "Test"}).status_code == 403
    # la liste des rendez-vous est filtrée de force sur le patient connecté
    r = client.get("/api/rest/rendez-vous", params={"patient_id": "P002"}, headers=patient)
    assert r.json()["params"] == {"patient_id": "P001"}


def test_medecin_acces_a_tout(client, entetes):
    medecin = entetes("medecin")
    assert client.get("/api/rest/patients/P002", headers=medecin).status_code == 200
    assert client.post("/api/graphql", json={"query": "{ x }"}, headers=medecin).status_code == 200
    r = client.get("/api/orchestrateur/workflows", headers=medecin)
    assert r.json()["chemin"] == "/workflows"


def test_soap_la_gateway_ajoute_ws_security(client, entetes, services):
    r = client.post("/api/soap", content=ENVELOPPE, headers=entetes("medecin"))
    assert r.status_code == 200
    envoye = services.requetes[-1].content.decode()
    assert "UsernameToken" in envoye and "cnam2026" in envoye and "P001" in envoye
    assert client.post("/api/soap", content=b"pas du xml", headers=entetes("medecin")).status_code == 400


def test_503_si_service_arrete(client, entetes, services):
    services.arretes.add(8001)  # rest-portail
    r = client.get("/api/rest/medecins", headers=entetes("admin"))
    assert r.status_code == 503 and "rest-portail" in r.json()["detail"]
    sante = client.get("/health").json()["services"]
    assert sante["rest-portail"] == "indisponible" and sante["soap-cnam"] == "ok"


def test_pont_rest_vers_grpc(client, entetes):
    r = client.get("/api/telemetrie/P003/mesures", headers=entetes("medecin"))
    assert r.json()[0]["patient_id"] == "P003" and r.json()[0]["spo2"] == 97
    assert r.json()[0]["horodatage"].startswith("2023-11-14")
    # télémétrie arrêtée → 503
    assert client.get("/api/telemetrie/P003/alertes", headers=entetes("medecin")).status_code == 503


def test_identifiant_de_requete_transmis(client, entetes, services):
    r = client.get("/api/rest/medecins", headers={**entetes("admin"), "X-Request-ID": "demo-42"})
    assert r.headers["X-Request-ID"] == "demo-42"
    assert services.requetes[-1].headers["X-Request-ID"] == "demo-42"


# ---------- Contournement par « .. » ----------
@pytest.mark.parametrize("chemin", [
    "/api/rest/patients/P001/%2e%2e/P002",
    "/api/rest/patients/P001/%2e%2e/P002/ordonnances",
    "/api/rest/patients/P001/%2e%2e/%2e%2e/urgences",
    "/api/rest/patients/P001/%252e%252e/P002",  # double encodage
    "/api/rest/rendez-vous/%3Fpatient_id=P002",  # « ? » caché dans le chemin
])
def test_chemin_detourne_refuse_400(client, entetes, services, chemin):
    entete = entetes("P001")
    assert client.get(chemin, headers=entete).status_code == 400
    assert services.requetes == []  # rien n'a été relayé


def test_normaliser_supprime_les_segments_vides():
    assert acces.normaliser("patients//P001/") == "patients/P001"


def test_patient_prefixe_ne_suffit_pas(client, entetes):
    # P0010 commence par P001 mais n'est pas P001
    assert client.get("/api/rest/patients/P0010", headers=entetes("P001")).status_code == 403


# ---------- Admin limité à une liste blanche ----------
@pytest.mark.parametrize("methode, chemin", [
    ("GET", "/api/rest/patients/P002"), ("GET", "/api/rest/patients/P002/ordonnances"),
    ("GET", "/api/rest/urgences"), ("GET", "/api/rest/rendez-vous"),
    ("GET", "/api/orchestrateur/workflows"), ("POST", "/api/graphql"), ("POST", "/api/soap"),
    ("GET", "/api/telemetrie/alertes"),
])
def test_admin_interdit_donnees_medicales_403(client, entetes, methode, chemin):
    assert client.request(methode, chemin, headers=entetes("admin")).status_code == 403


def test_seul_l_admin_gere_les_medecins(client, entetes):
    acces.verifier_role("POST", "medecins", "ADMIN")  # ne lève pas
    for nom in ("medecin", "P001"):
        assert client.post("/api/rest/medecins", json={}, headers=entetes(nom)).status_code == 403


def test_statistiques_reservees_admin(client, entetes, monkeypatch):
    def repondre(requete):
        if requete.url.port == 8004:  # orchestrateur arrêté
            raise httpx.ConnectError("connexion refusée")
        return httpx.Response(200, json=[{"nom": "Trabelsi", "statut": "CONFIRME"},
                                         {"nom": "Haddad", "statut": "ANNULE"}])
    monkeypatch.setattr(relais, "transport", httpx.MockTransport(repondre))
    for nom in ("medecin", "P001"):
        assert client.get("/api/admin/statistiques", headers=entetes(nom)).status_code == 403
    r = client.get("/api/admin/statistiques", headers=entetes("admin"))
    assert r.status_code == 200 and r.json() == {  # des nombres, aucun nom
        "medecins": 2, "creneaux_libres": 2, "rendez_vous_confirmes": 1, "workflows_urgence": None}


# ---------- Rendez-vous d'urgence : le patient ne peut ni l'annuler ni le déplacer ----------
@pytest.mark.parametrize("methode", ["DELETE", "PUT"])
def test_patient_ne_touche_pas_au_rdv_d_urgence(client, entetes, services, methode):
    patient = entetes("P001")
    r = client.request(methode, "/api/rest/rendez-vous/3", headers=patient)
    assert r.status_code == 403 and "urgence" in r.json()["detail"]
    assert all(q.method == "GET" for q in services.requetes)  # rien n'a été relayé
    assert client.get("/api/rest/rendez-vous/3", headers=patient).status_code == 200
    assert client.request(methode, "/api/rest/rendez-vous/1", headers=patient).status_code == 200


def test_medecin_peut_annuler_un_rdv_d_urgence(client, entetes):
    assert client.delete("/api/rest/rendez-vous/3", headers=entetes("medecin")).status_code == 200


def test_le_motif_ne_fait_pas_l_urgence(client, entetes):
    # RDV 1 : motif « URGENCE : test » écrit par le patient, mais urgence = False → annulable
    assert client.delete("/api/rest/rendez-vous/1", headers=entetes("P001")).status_code == 200


def test_statistiques_sans_les_simulations(client, entetes, monkeypatch):
    def repondre(requete):
        workflows = [{"source": "CAPTEUR"}, {"source": "SIMULATION"}]
        return httpx.Response(200, json=workflows if requete.url.port == 8004 else [])
    monkeypatch.setattr(relais, "transport", httpx.MockTransport(repondre))
    r = client.get("/api/admin/statistiques", headers=entetes("admin"))
    assert r.json()["workflows_urgence"] == 1

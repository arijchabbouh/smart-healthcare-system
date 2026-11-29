import jwt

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

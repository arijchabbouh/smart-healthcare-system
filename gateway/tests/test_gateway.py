import os
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import bcrypt
import httpx
import jwt
import pytest

from app import acces, journal, limite, relais
from app.data import UTILISATEURS
from app.securite import JWT_SECRET
from tests.conftest import HACHAGES_PRODUCTION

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
    assert "UsernameToken" in envoye and os.environ["SOAP_PASSWORD"] in envoye and "P001" in envoye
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


# ---------- Mots de passe et limite de connexion ----------
def essai(client, nom, mot_de_passe):
    return client.post("/auth/login", json={"username": nom, "password": mot_de_passe})


def test_mots_de_passe_haches_en_bcrypt_12_rounds_en_production():
    assert all(h.startswith("$2b$12$") for h in HACHAGES_PRODUCTION.values())
    assert bcrypt.checkpw(b"medecin123", HACHAGES_PRODUCTION["medecin"].encode())


def test_12_rounds_par_defaut():
    env = {k: v for k, v in os.environ.items() if k != "BCRYPT_ROUNDS"}
    r = subprocess.run([sys.executable, "-c", "from app import securite; print(securite.HACHAGE_FACTICE)"],
                       env=env, capture_output=True, cwd=pathlib.Path(__file__).parents[1])
    assert r.stdout.startswith(b"$2b$12$")


@pytest.mark.parametrize("nom, mot_de_passe", [
    ("medecin", "faux"), ("medecin", ""), ("inconnu", "medecin123"),
    ("medecin", "medecin123" + "x" * 100), ("medecin", "medecin123\0"),
    ("medecin", UTILISATEURS["medecin"]["hachage"]),  # le hachage n'est pas le mot de passe
])
def test_mauvais_mot_de_passe_401(client, nom, mot_de_passe):
    assert essai(client, nom, mot_de_passe).status_code == 401


def test_429_au_6e_essai_meme_avec_le_bon_mot_de_passe(client):
    assert [essai(client, "medecin", "faux").status_code for _ in range(5)] == [401] * 5
    r = essai(client, "medecin", "medecin123")
    assert r.status_code == 429 and 0 < int(r.headers["Retry-After"]) <= 300
    assert essai(client, "admin", "admin123").status_code == 200  # les autres comptes marchent


def test_retry_after_jamais_au_dela_de_300(client, monkeypatch):
    for _ in range(5):
        essai(client, "medecin", "faux")
    fige = limite.time.monotonic()  # même instant que le blocage (horloge Windows à ~15 ms)
    monkeypatch.setattr(limite.time, "monotonic", lambda: fige)
    limite._bloques["medecin"] = fige + 300
    assert essai(client, "medecin", "faux").headers["Retry-After"] == "300"


def test_429_aussi_pour_un_identifiant_inconnu(client):
    codes = [essai(client, "inconnu", "x").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]  # on ne devine pas quels comptes existent


def test_connexion_reussie_remet_le_compteur_a_zero(client):
    for _ in range(2):
        assert [essai(client, "medecin", "faux").status_code for _ in range(4)] == [401] * 4
        assert essai(client, "medecin", "medecin123").status_code == 200


def test_blocage_termine_apres_5_minutes(client, monkeypatch):
    for _ in range(5):
        essai(client, "medecin", "faux")
    debut = limite.time.monotonic()
    monkeypatch.setattr(limite.time, "monotonic", lambda: debut + 290)
    assert essai(client, "medecin", "medecin123").status_code == 429
    monkeypatch.setattr(limite.time, "monotonic", lambda: debut + 301)
    assert essai(client, "medecin", "medecin123").status_code == 200


def test_echecs_anciens_oublies(client, monkeypatch):
    for _ in range(4):
        essai(client, "medecin", "faux")
    plus_tard = limite.time.monotonic() + 301
    monkeypatch.setattr(limite.time, "monotonic", lambda: plus_tard)
    assert [essai(client, "medecin", "faux").status_code for _ in range(2)] == [401, 401]


def test_essais_simultanes_ne_depassent_pas_la_limite(client):
    with ThreadPoolExecutor(12) as groupe:
        codes = list(groupe.map(lambda _: essai(client, "medecin", "faux").status_code, range(12)))
    assert codes.count(401) == 5 and codes.count(429) == 7


# ---------- Démarrage ----------
@pytest.mark.parametrize("valeur", [None, "", "   "])
@pytest.mark.parametrize("nom", ["JWT_SECRET", "SOAP_PASSWORD"])
def test_demarrage_refuse_sans_secret(nom, valeur):
    env = {k: v for k, v in os.environ.items() if k != nom}
    if valeur is not None:
        env[nom] = valeur
    r = subprocess.run([sys.executable, "-c", "import app.main"], env=env, capture_output=True,
                       cwd=pathlib.Path(__file__).parents[1])
    assert r.returncode != 0 and f"{nom} manquant".encode() in r.stderr


# ---------- Journal d'accès ----------
def lignes_du_journal(client, entetes, **filtres):
    r = client.get("/api/admin/journal", params=filtres, headers=entetes("admin"))
    assert r.status_code == 200
    return [l for l in r.json() if l["chemin"] != "/api/admin/journal"]  # sans les consultations


def test_journal_enregistre_l_acces(client, entetes):
    client.get("/api/rest/patients/P002/ordonnances?note=secret",
               headers={**entetes("medecin"), "X-Request-ID": "demo-43"})
    [ligne] = lignes_du_journal(client, entetes)
    assert ligne.pop("date").endswith("+00:00")
    assert ligne == {"identifiant": "medecin", "role": "MEDECIN", "methode": "GET",
                     "chemin": "/api/rest/patients/P002/ordonnances", "patients": ["P002"],
                     "code": 200, "request_id": "demo-43"}


def test_journal_enregistre_les_refus(client, entetes):
    patient = entetes("P001")
    client.get("/api/rest/patients/P002", headers=patient)                  # 403
    client.get("/api/rest/patients/P001/%2e%2e/P002", headers=patient)      # 400
    client.get("/api/rest/rendez-vous/2", headers=patient)                  # 403, RDV de P002
    client.post("/api/graphql", json={"query": "{ x }"}, headers=entetes("admin"))  # 403
    client.get("/api/rest/patients/P003")                                   # 401, sans jeton
    lignes = lignes_du_journal(client, entetes)[::-1]
    assert [(l["identifiant"], l["code"], l["patients"]) for l in lignes] == [
        ("P001", 403, ["P002"]), ("P001", 400, []), ("P001", 403, ["P002"]),
        ("admin", 403, []), (None, 401, ["P003"])]


@pytest.mark.parametrize("methode, chemin, journalise", [
    ("GET", "/api/rest/patients/P001", True), ("GET", "/api/rest//patients/P001", True),
    ("GET", "/api/rest/urgences", True), ("GET", "/api/soap", True), ("POST", "/api/graphql", True),
    ("GET", "/api/telemetrie/P001/mesures", True), ("GET", "/api/orchestrateur/workflows", True),
    ("GET", "/api/rest/medecins/%2e%2e/patients/P002", True),
    ("GET", "/api/rest/medecins", False), ("GET", "/api/rest/creneaux", False), ("GET", "/health", False),
])
def test_journal_routes_concernees(client, entetes, methode, chemin, journalise):
    client.request(methode, chemin, headers=entetes("medecin"))
    assert len(lignes_du_journal(client, entetes)) == journalise


def test_journal_patient_soap_et_telemetrie(client, entetes):
    client.post("/api/soap", content=ENVELOPPE, headers=entetes("medecin"))
    client.get("/api/telemetrie/P003/mesures", headers=entetes("medecin"))
    assert [l["patients"] for l in lignes_du_journal(client, entetes)] == [["P003"], ["P001"]]


def test_journal_patients_declares_par_graphql(client, entetes, monkeypatch):
    def repondre(requete):
        return httpx.Response(200, json={"data": {}}, headers={"X-Patients-Consultes": "P002,P004"})
    monkeypatch.setattr(relais, "transport", httpx.MockTransport(repondre))
    r = client.post("/api/graphql", json={"query": "{ patients { nom } }"}, headers=entetes("medecin"))
    assert "X-Patients-Consultes" not in r.headers  # interne
    assert lignes_du_journal(client, entetes)[0]["patients"] == ["P002", "P004"]


def test_journal_patients_dans_la_reponse(client, entetes, monkeypatch):
    def repondre(requete):
        return httpx.Response(200, json=[{"patient_id": "P005"}, {"patient_id": "P001"}, {"patient_id": "x"}])
    monkeypatch.setattr(relais, "transport", httpx.MockTransport(repondre))
    client.get("/api/orchestrateur/workflows", headers=entetes("medecin"))
    assert lignes_du_journal(client, entetes)[0]["patients"] == ["P001", "P005"]


def test_journal_sans_secret_ni_corps(client, entetes):
    entete = entetes("medecin")
    client.post("/api/graphql", json={"query": "{ motSecret }"}, headers=entete)
    client.post("/api/soap", content=ENVELOPPE, headers=entete)
    client.get("/api/rest/patients/P001", params={"jeton": "abc-secret"},
               headers={**entete, "X-Request-ID": entete["Authorization"]})  # jeton glissé dans l'en-tête
    texte = journal.FICHIER.read_text(encoding="utf-8")
    assert len(texte.splitlines()) == 3
    for interdit in ("motSecret", "abc-secret", "Bearer", entete["Authorization"].split()[1],
                     os.environ["SOAP_PASSWORD"], "medecin123", "verifierDroitsCNAM"):
        assert interdit not in texte


def test_journal_pas_de_fausse_ligne(client, entetes):
    client.get("/api/rest/patients/P001%0A%7B%22identifiant%22%3A%22admin%22%7D", headers=entetes("medecin"))
    assert len(journal.FICHIER.read_text(encoding="utf-8").splitlines()) == 1


def test_journal_filtres_et_ordre(client, entetes):
    for nom, pid in (("medecin", "P001"), ("medecin", "P002"), ("P001", "P001")):
        client.get(f"/api/rest/patients/{pid}", headers=entetes(nom))
    qui = lambda **f: [(l["identifiant"], l["patients"][0]) for l in lignes_du_journal(client, entetes, **f)]
    assert qui() == [("P001", "P001"), ("medecin", "P002"), ("medecin", "P001")]  # récent d'abord
    assert qui(patient_id="P001") == [("P001", "P001"), ("medecin", "P001")]
    assert qui(identifiant="medecin") == [("medecin", "P002"), ("medecin", "P001")]
    assert qui(patient_id="P002", identifiant="P001") == []
    r = client.get("/api/admin/journal", params={"identifiant": "medecin", "limite": 1}, headers=entetes("admin"))
    assert [l["patients"] for l in r.json()] == [["P002"]]
    assert client.get("/api/admin/journal?limite=0", headers=entetes("admin")).status_code == 422


def test_journal_reserve_a_l_admin_et_en_lecture_seule(client, entetes):
    assert client.get("/api/admin/journal").status_code == 401
    for nom in ("medecin", "P001"):
        assert client.get("/api/admin/journal", headers=entetes(nom)).status_code == 403
    client.get("/api/rest/patients/P001", headers=entetes("medecin"))
    for methode in ("POST", "PUT", "PATCH", "DELETE"):
        assert client.request(methode, "/api/admin/journal", headers=entetes("admin")).status_code == 405
    assert len(lignes_du_journal(client, entetes)) == 1


def test_consultation_du_journal_journalisee(client, entetes):
    client.get("/api/admin/journal?patient_id=P002", headers=entetes("admin"))
    client.get("/api/admin/journal", headers=entetes("medecin"))     # refus
    client.delete("/api/admin/journal", headers=entetes("admin"))    # impossible
    lignes = client.get("/api/admin/journal", headers=entetes("admin")).json()[::-1]
    assert [(l["identifiant"], l["methode"], l["patients"], l["code"]) for l in lignes] == [
        ("admin", "GET", ["P002"], 200), ("medecin", "GET", [], 403), (None, "DELETE", [], 405)]


def test_rotation_au_dela_de_la_taille_max(client, entetes, monkeypatch):
    monkeypatch.setattr(journal, "TAILLE_MAX", 1)  # une ligne par fichier
    entete, admin = entetes("medecin"), entetes("admin")
    for pid in ("P001", "P002", "P003", "P004"):
        client.get(f"/api/rest/patients/{pid}", headers=entete)
    jour = datetime.now(timezone.utc).strftime("%Y%m%d")
    assert [f.name for f in journal.archives()] == [  # aucune archive écrasée
        f"acces-{jour}.jsonl", f"acces-{jour}-2.jsonl", f"acces-{jour}-3.jsonl"]
    monkeypatch.setattr(journal, "TAILLE_MAX", 5 * 1024 * 1024)
    r = client.get("/api/admin/journal", headers=admin)  # les archives restent lisibles
    assert [l["patients"] for l in r.json()] == [["P004"], ["P003"], ["P002"], ["P001"]]
    r = client.get("/api/admin/journal?limite=2&identifiant=medecin", headers=admin)
    assert [l["patients"] for l in r.json()] == [["P004"], ["P003"]]


def test_archives_triees_par_numero(client):
    for nom in ("acces-20261129-10.jsonl", "acces-20261129-2.jsonl", "acces-20261129.jsonl",
                "acces-20261128-3.jsonl", "autre-20261129.jsonl"):
        (journal.FICHIER.parent / nom).touch()
    assert [f.name for f in journal.archives()] == [
        "acces-20261128-3.jsonl", "acces-20261129.jsonl", "acces-20261129-2.jsonl", "acces-20261129-10.jsonl"]


def test_pas_de_rotation_sous_5_mo(client, entetes):
    assert journal.TAILLE_MAX == 5 * 1024 * 1024
    for _ in range(3):
        client.get("/api/rest/patients/P001", headers=entetes("medecin"))
    assert journal.archives() == []


def test_archivage_impossible_on_continue(client, entetes, monkeypatch):
    def panne(self, cible):
        raise OSError("renommage refusé")
    entete = entetes("medecin")
    monkeypatch.setattr(journal, "TAILLE_MAX", 1)
    monkeypatch.setattr(pathlib.Path, "rename", panne)
    assert [client.get("/api/rest/patients/P001", headers=entete).status_code for _ in range(2)] == [200, 200]
    assert len(journal.FICHIER.read_text(encoding="utf-8").splitlines()) == 2


def test_journal_indisponible_503_sans_donnees(client, entetes, monkeypatch):
    def panne(*args):
        raise OSError("disque plein")
    entete = entetes("medecin")
    monkeypatch.setattr(journal, "ecrire", panne)
    r = client.get("/api/rest/patients/P001", headers=entete)
    assert r.status_code == 503 and r.json() == {"detail": "Journal d'accès indisponible"}
    assert client.get("/api/rest/medecins", headers=entete).status_code == 200  # non journalisé

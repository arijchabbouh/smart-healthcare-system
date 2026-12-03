from app import telemetrie
from tests.conftest import TelemetrieArretee

FICHE = {"patientId": "P001", "workflowId": "WF-0001", "alerteType": "TACHYCARDIE",
         "alerteMessage": "TACHYCARDIE : 168 bpm", "valeurMesuree": 168, "droitsOuverts": True,
         "priseEnCharge": "APCI 100 %", "tauxPriseEnCharge": 100,
         "antecedents": ["Insuffisance cardiaque (2019)"], "intervention": "AMBULANCE"}

CREER = """mutation($f: FicheUrgenceInput!) {
  creerFicheUrgence(fiche: $f) { id statut patient { nom } }
}"""


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_dossier_complet_en_une_requete(gql):
    r = gql('{ patient(id: "P001") { nom niveauRisque traitementEnCours { nom } '
            'historiqueSoins(type: CONSULTATION) { date } } }')
    p = r["data"]["patient"]
    assert p["nom"] == "Ben Salah" and p["niveauRisque"] == "ELEVE"
    assert len(p["traitementEnCours"]) == 3
    assert [s["date"] for s in p["historiqueSoins"]] == ["2026-10-14", "2026-06-02"]


def test_patient_inconnu_renvoie_null(gql):
    assert gql('{ patient(id: "P999") { nom } }')["data"]["patient"] is None


def test_filtres_patients(gql):
    ids = lambda r: [p["id"] for p in r["data"]["patients"]]
    assert ids(gql('{ patients(filtre: {service: "cardiologie"}) { id } }')) == ["P001", "P004"]
    assert ids(gql('{ patients(filtre: {niveauRisqueMinimum: MOYEN}) { id } }')) == [
        "P001", "P002", "P003", "P005"]
    assert ids(gql('{ patients(filtre: {pathologie: "diab"}) { id } }')) == ["P003"]


def test_agregation_resume_soins(gql):
    r = gql('{ patient(id: "P001") { resumeSoins(par: TYPE) { cle nombre coutTotal } } }')
    assert r["data"]["patient"]["resumeSoins"] == [
        {"cle": "CONSULTATION", "nombre": 2, "coutTotal": 110.0},
        {"cle": "EXAMEN", "nombre": 1, "coutTotal": 120.0}]


def test_constantes_et_alertes_via_grpc(gql):
    r = gql('{ patient(id: "P001") { dernieresConstantes { frequenceCardiaque temperature } '
            'alertesRecentes { type niveau } } }')
    p = r["data"]["patient"]
    assert p["dernieresConstantes"] == [{"frequenceCardiaque": 165, "temperature": 36.8}]
    assert p["alertesRecentes"] == [{"type": "TACHYCARDIE", "niveau": "CRITIQUE"}]


def test_telemetrie_arretee_le_dossier_reste_lisible(gql, monkeypatch):
    monkeypatch.setattr(telemetrie, "stub", TelemetrieArretee())
    r = gql('{ patient(id: "P001") { nom dernieresConstantes { spo2 } } }')
    assert r["data"]["patient"] == {"nom": "Ben Salah", "dernieresConstantes": []}


def test_mutation_creer_fiche_puis_statistiques(gql):
    r = gql(CREER, {"f": FICHE})
    fiche = r["data"]["creerFicheUrgence"]
    assert fiche["statut"] == "OUVERTE" and fiche["patient"]["nom"] == "Ben Salah"

    stats = gql("{ statistiques { nombrePatients fichesOuvertes fichesTotal } "
                "fichesUrgence { workflowId } }")["data"]
    assert stats["statistiques"] == {"nombrePatients": 5, "fichesOuvertes": 1, "fichesTotal": 1}
    assert stats["fichesUrgence"] == [{"workflowId": "WF-0001"}]


def test_mutation_patient_inconnu_erreur(gql):
    r = gql(CREER, {"f": {**FICHE, "patientId": "P999"}})
    assert r["data"] is None and "P999" in r["errors"][0]["message"]


# ---------- Suivi des fiches ----------
CHANGER = "mutation($id: Int!, $s: StatutFiche!) { changerStatutFiche(id: $id, statut: $s) { statut } }"


def test_fiche_prise_en_charge_puis_cloturee(gql):
    gql(CREER, {"f": FICHE})
    for statut in ("PRISE_EN_CHARGE", "CLOTUREE"):
        r = gql(CHANGER, {"id": 1, "s": statut})
        assert r["data"]["changerStatutFiche"]["statut"] == statut
    assert gql("{ statistiques { fichesOuvertes } }")["data"]["statistiques"]["fichesOuvertes"] == 0


def test_transitions_interdites(gql):
    gql(CREER, {"f": FICHE})
    assert "impossible" in gql(CHANGER, {"id": 1, "s": "CLOTUREE"})["errors"][0]["message"]
    gql(CHANGER, {"id": 1, "s": "PRISE_EN_CHARGE"})
    gql(CHANGER, {"id": 1, "s": "CLOTUREE"})
    assert "impossible" in gql(CHANGER, {"id": 1, "s": "PRISE_EN_CHARGE"})["errors"][0]["message"]
    assert "introuvable" in gql(CHANGER, {"id": 99, "s": "CLOTUREE"})["errors"][0]["message"]


def test_champ_simulation_de_la_fiche(gql):
    gql(CREER, {"f": FICHE})
    gql(CREER, {"f": {**FICHE, "simulation": True}})
    fiches = gql("{ fichesUrgence { simulation } }")["data"]["fichesUrgence"]
    assert sorted(f["simulation"] for f in fiches) == [False, True]  # visible, avec son badge


def test_simulation_hors_historique_et_statistiques(gql):
    requete = ('{ patient(id: "P001") { historiqueSoins { type } resumeSoins { cle nombre } } '
               'statistiques { fichesOuvertes fichesTotal } }')
    avant = gql(requete)["data"]
    gql(CREER, {"f": {**FICHE, "simulation": True}})
    assert gql(requete)["data"] == avant
    gql(CREER, {"f": FICHE})  # une vraie urgence, elle, est comptée
    apres = gql(requete)["data"]
    assert {"cle": "URGENCE", "nombre": 1} in apres["patient"]["resumeSoins"]
    assert apres["statistiques"] == {"fichesOuvertes": 1, "fichesTotal": 1}


# ---------- Patients consultés (journal d'accès de la gateway) ----------
def consultes(client, requete):
    return client.post("/graphql", json={"query": requete}).headers.get("X-Patients-Consultes")


def test_en_tete_patients_consultes(client, gql):
    assert consultes(client, '{ patient(id: "P002") { nom } }') == "P002"
    assert consultes(client, '{ patient(id: "\\u0050002") { nom } }') == "P002"  # id déguisé
    assert consultes(client, '{ a: patient(id: "P001") { nom } b: patient(id: "P003") { nom } }') == "P001,P003"
    assert consultes(client, "{ patients { nom } }") == "P001,P002,P003,P004,P005"
    assert consultes(client, "{ statistiques { nombrePatients } }") is None
    gql(CREER, {"f": FICHE})
    assert consultes(client, "{ fichesUrgence { priseEnCharge } }") == "P001"


def test_allergies_et_groupe_sanguin(gql):
    p = gql('{ patient(id: "P003") { allergies groupeSanguin } }')["data"]["patient"]
    assert p == {"allergies": ["Aspirine", "Iode"], "groupeSanguin": "B+"}

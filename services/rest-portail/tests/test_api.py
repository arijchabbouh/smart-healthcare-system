from datetime import datetime, timedelta

import pytest

from app import data


def premier_creneau_libre(client, specialite="cardiologie"):
    return client.get("/creneaux", params={"specialite": specialite}).json()[0]["id"]


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_lire_patient(client):
    r = client.get("/patients/P001")
    assert r.status_code == 200
    assert r.json()["nom"] == "Ben Salah"


def test_patient_introuvable(client):
    assert client.get("/patients/P999").status_code == 404


def test_modifier_coordonnees_seulement(client):
    r = client.put("/patients/P002", json={"telephone": "+216 20 000 000", "nom": "Pirate"})
    assert r.status_code == 200
    assert r.json()["telephone"] == "+216 20 000 000"
    assert r.json()["nom"] == "Trabelsi"  # le nom n'est pas modifiable


def test_ordonnances_triees(client):
    dates = [o["date"] for o in client.get("/patients/P001/ordonnances").json()]
    assert dates == sorted(dates, reverse=True) and len(dates) == 2


def test_cycle_complet_rendez_vous(client):
    c1 = premier_creneau_libre(client)
    r = client.post("/rendez-vous", json={"patient_id": "P001", "creneau_id": c1, "motif": "Contrôle"})
    assert r.status_code == 201
    rdv = r.json()
    assert rdv["statut"] == "CONFIRME"

    # le créneau n'est plus proposé et ne peut pas être pris deux fois
    assert c1 not in [c["id"] for c in client.get("/creneaux").json()]
    r2 = client.post("/rendez-vous", json={"patient_id": "P002", "creneau_id": c1, "motif": "Autre"})
    assert r2.status_code == 409

    # déplacer
    c2 = premier_creneau_libre(client)
    r = client.put(f"/rendez-vous/{rdv['id']}", json={"creneau_id": c2})
    assert r.json()["creneau_id"] == c2
    assert c1 in [c["id"] for c in client.get("/creneaux").json()]  # ancien créneau libéré

    # annuler
    assert client.delete(f"/rendez-vous/{rdv['id']}").status_code == 204
    assert client.get(f"/rendez-vous/{rdv['id']}").json()["statut"] == "ANNULE"


def test_validation_motif_trop_court(client):
    r = client.post("/rendez-vous", json={"patient_id": "P001", "creneau_id": 1, "motif": "x"})
    assert r.status_code == 422


def test_urgence_ambulance(client):
    r = client.post("/urgences", json={"patient_id": "P001", "type": "AMBULANCE",
                                       "motif": "Tachycardie 170 bpm"})
    assert r.status_code == 201
    details = r.json()["details"]
    assert "Ariana" in details and "SAMU 190 (simulé)" in details and "dépêch" not in details


def test_urgence_consultation_cree_un_rendez_vous(client):
    r = client.post("/urgences", json={"patient_id": "P004", "type": "CONSULTATION_URGENTE",
                                       "motif": "Palpitations"})
    assert r.status_code == 201
    rdv_id = r.json()["rendez_vous_id"]
    rdv = client.get(f"/rendez-vous/{rdv_id}").json()
    assert rdv["motif"].startswith("URGENCE") and rdv["urgence"] is True


def test_client_ne_choisit_pas_le_champ_urgence(client):
    r = client.post("/rendez-vous", json={"patient_id": "P001", "motif": "URGENCE : test",
                                          "creneau_id": premier_creneau_libre(client), "urgence": True})
    assert r.status_code == 201 and r.json()["urgence"] is False


def test_filtre_medecins(client):
    assert len(client.get("/medecins").json()) == 4
    assert [m["id"] for m in client.get("/medecins", params={"specialite": "cardiologie"}).json()] == ["M01"]
    assert client.get("/medecins/M99").status_code == 404


# ---------- Gestion des médecins (admin) ----------
def test_creer_medecin_avec_ses_creneaux(client):
    r = client.post("/medecins", json={"nom": "Dr. Amel Ferchichi", "specialite": "cardiologie"})
    assert r.status_code == 201 and r.json()["id"] == "M05"
    assert client.get("/medecins/M05").json()["nom"] == "Dr. Amel Ferchichi"
    creneaux = client.get("/creneaux", params={"specialite": "cardiologie"}).json()
    assert sum(c["medecin_id"] == "M05" for c in creneaux) == 20  # 4 par jour, 5 jours


def test_creer_medecin_invalide_422(client):
    for corps in ({"nom": "Dr. Test", "specialite": "astrologie"}, {"nom": "Dr. Test"},
                  {"nom": "", "specialite": "urgences"}):
        assert client.post("/medecins", json=corps).status_code == 422
    assert len(client.get("/medecins").json()) == 4


def ajouter_medecin(client, specialite="cardiologie"):
    r = client.post("/medecins", json={"nom": "Dr. Amel Ferchichi", "specialite": specialite})
    return r.json()["id"]


def test_supprimer_dernier_medecin_de_la_specialite_409(client):
    r = client.delete("/medecins/M04")  # seul médecin « urgences »
    assert r.status_code == 409 and "urgences" in r.json()["detail"]
    r = client.post("/urgences", json={"patient_id": "P004", "type": "CONSULTATION_URGENTE",
                                       "motif": "Palpitations"})
    assert r.status_code == 201  # la consultation urgente reste possible


def test_supprimer_medecin_et_ses_creneaux_libres(client):
    ajouter_medecin(client)
    assert client.delete("/medecins/M01").status_code == 204
    assert client.get("/medecins/M01").status_code == 404
    creneaux = client.get("/creneaux", params={"specialite": "cardiologie"}).json()
    assert {c["medecin_id"] for c in creneaux} == {"M05"}
    assert client.get("/patients/P001/ordonnances").json()[0]["medecin_id"] == "M01"  # historique gardé


def test_supprimer_medecin_inconnu_404(client):
    assert client.delete("/medecins/M99").status_code == 404


def test_supprimer_medecin_avec_rendez_vous_409(client):
    ajouter_medecin(client)
    rdv = client.post("/rendez-vous", json={"patient_id": "P001", "motif": "Contrôle",
                                            "creneau_id": premier_creneau_libre(client)}).json()
    assert client.delete("/medecins/M01").status_code == 409
    assert client.get("/medecins/M01").status_code == 200  # rien n'a été supprimé
    client.delete(f"/rendez-vous/{rdv['id']}")             # une fois annulé, on peut supprimer
    assert client.delete("/medecins/M01").status_code == 204


def test_id_de_medecin_jamais_reutilise(client):
    assert ajouter_medecin(client, "urgences") == "M05"
    assert client.delete("/medecins/M05").status_code == 204
    assert ajouter_medecin(client, "urgences") == "M06"


# ---------- Simulations isolées ----------
@pytest.mark.parametrize("type_urgence", ["AMBULANCE", "CONSULTATION_URGENTE", "ORIENTATION_URGENCES"])
def test_simulation_ne_declenche_rien_de_reel(client, type_urgence):
    creneaux = client.get("/creneaux").json()
    r = client.post("/urgences", json={"patient_id": "P001", "type": type_urgence,
                                       "motif": "Exercice", "simulation": True})
    assert r.status_code == 201
    urgence = r.json()
    assert urgence["simulation"] is True and urgence["rendez_vous_id"] is None
    assert urgence["details"] == "SIMULATION : aucune intervention réelle"
    assert client.get("/creneaux").json() == creneaux  # aucun créneau pris
    assert client.get("/rendez-vous").json() == []


def test_urgences_reelles_sans_les_simulations(client):
    for simulation in (True, False):
        client.post("/urgences", json={"patient_id": "P001", "type": "AMBULANCE",
                                       "motif": "Tachycardie", "simulation": simulation})
    assert [u["simulation"] for u in client.get("/urgences").json()] == [False]
    assert [u["simulation"] for u in client.get("/urgences?simulation=true").json()] == [True]


# ---------- Consultation urgente : dans les 4 heures, jamais le lendemain ----------
def consultation_urgente(client, simulation=False):
    return client.post("/urgences", json={"patient_id": "P004", "type": "CONSULTATION_URGENTE",
                                          "motif": "Palpitations", "simulation": simulation})


def debut_du_creneau(client, rdv_id):
    creneau_id = client.get(f"/rendez-vous/{rdv_id}").json()["creneau_id"]
    return data.CRENEAUX[creneau_id].debut


def test_garde_des_urgences_heure_par_heure(client):
    urgences = client.get("/creneaux", params={"specialite": "urgences"}).json()
    assert len(urgences) == 120  # 24 h sur 24, 5 jours
    premier = datetime.fromisoformat(urgences[0]["debut"])
    assert timedelta(0) < premier - datetime.now() <= timedelta(hours=1)


def test_consultation_urgente_dans_les_4_heures_puis_409(client):
    debuts = []
    while (r := consultation_urgente(client)).status_code == 201:
        debuts.append(debut_du_creneau(client, r.json()["rendez_vous_id"]))
    assert len(debuts) == 4  # les 4 prochaines heures, pas une de plus
    assert all(timedelta(0) < d - datetime.now() <= timedelta(hours=4) for d in debuts)
    assert r.status_code == 409 and r.json()["detail"] == "Aucun créneau d'urgence dans les 4 heures"
    assert consultation_urgente(client, simulation=True).status_code == 409  # la simulation aussi


def test_pas_de_creneau_le_lendemain(client):
    for c in data.CRENEAUX.values():
        if c.specialite == "urgences":
            c.debut += timedelta(hours=20)  # la garde ne reprend que demain
    assert consultation_urgente(client).status_code == 409
    assert client.get("/rendez-vous").json() == []


def test_orientation_vers_les_urgences(client):
    r = client.post("/urgences", json={"patient_id": "P004", "type": "ORIENTATION_URGENCES",
                                       "motif": "Hypertension 195 mmHg"})
    assert r.status_code == 201 and r.json()["rendez_vous_id"] is None
    assert r.json()["details"] == "Demande transmise au SAMU 190 (simulé) : orientation vers les urgences le jour même"


def test_creneaux_passes_non_proposes(client):
    passe = next(c for c in data.CRENEAUX.values() if c.specialite == "urgences")
    passe.debut = datetime.now() - timedelta(minutes=5)
    assert passe.id not in [c["id"] for c in client.get("/creneaux").json()]

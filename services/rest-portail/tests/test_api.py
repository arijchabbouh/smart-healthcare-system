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
    assert "Ariana" in r.json()["details"]


def test_urgence_consultation_cree_un_rendez_vous(client):
    r = client.post("/urgences", json={"patient_id": "P004", "type": "CONSULTATION_URGENTE",
                                       "motif": "Palpitations"})
    assert r.status_code == 201
    rdv_id = r.json()["rendez_vous_id"]
    assert client.get(f"/rendez-vous/{rdv_id}").json()["motif"].startswith("URGENCE")


def test_filtre_medecins(client):
    assert len(client.get("/medecins").json()) == 4
    assert [m["id"] for m in client.get("/medecins", params={"specialite": "cardiologie"}).json()] == ["M01"]
    assert client.get("/medecins/M99").status_code == 404

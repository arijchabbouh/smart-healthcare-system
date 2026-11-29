"""Les 4 services sont remplacés par des fonctions factices : on teste la logique du workflow seule.

TestClient est créé sans « with » : le cycle de vie ne tourne pas, donc l'écoute gRPC
n'est pas lancée pendant les tests.
"""
import pytest
from fastapi.testclient import TestClient

from app import clients, data
from app.main import app


class FauxServices:
    def __init__(self):
        self.droits = {"droits_ouverts": True, "taux": 100, "motif": "APCI : Insuffisance cardiaque"}
        self.soap_en_panne = False
        self.rest_en_panne = False
        self.urgences: list[tuple] = []
        self.fiches: list[dict] = []

    def consulter_historique(self, patient_id):
        if self.soap_en_panne:
            raise ConnectionError("SOAP injoignable")
        return ["Insuffisance cardiaque (2019)"]

    def verifier_droits(self, patient_id):
        if self.soap_en_panne:
            raise ConnectionError("SOAP injoignable")
        return self.droits

    def declencher_urgence(self, patient_id, type_urgence, motif):
        if self.rest_en_panne:
            raise ConnectionError("REST injoignable")
        self.urgences.append((patient_id, type_urgence))
        return {"id": 1, "details": f"{type_urgence} pour {patient_id}"}

    def creer_fiche(self, fiche):
        self.fiches.append(fiche)
        return {"id": len(self.fiches), "statut": "OUVERTE"}


@pytest.fixture
def services(monkeypatch):
    faux = FauxServices()
    for nom in ("consulter_historique", "verifier_droits", "declencher_urgence", "creer_fiche"):
        monkeypatch.setattr(clients, nom, getattr(faux, nom))
    return faux


@pytest.fixture
def client(services):
    data.reinitialiser()
    return TestClient(app)

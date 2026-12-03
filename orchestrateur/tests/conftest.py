"""Les 4 services sont remplacés par des fonctions factices : on teste la logique du workflow seule.

TestClient est créé sans « with » : le cycle de vie ne tourne pas, donc l'écoute gRPC
n'est pas lancée pendant les tests.
"""
import os

os.environ["SOAP_PASSWORD"] = "mdp-soap-des-tests"  # avant d'importer app

import pytest
from fastapi.testclient import TestClient

from app import clients, data
from app.main import app


class FauxServices:
    def __init__(self):
        self.apci = "Insuffisance cardiaque"
        self.droits = None  # par défaut : 100 % si l'acte est lié à l'APCI, 80 % sinon
        self.lie_apci: list[bool] = []  # valeurs reçues par verifier_droits
        self.soap_en_panne = False
        self.rest_en_panne = False
        self.urgences: list[tuple] = []
        self.simulations: list[bool] = []  # valeurs reçues par declencher_urgence
        self.creneau_urgent_libre = True    # sinon : aucun créneau d'urgence dans les 4 heures
        self.fiches: list[dict] = []
        self.cloturees: set[int] = set()  # fiches clôturées par le médecin
        self.graphql_en_panne = False

    def consulter_historique(self, patient_id):
        if self.soap_en_panne:
            raise ConnectionError("SOAP injoignable")
        return {"antecedents": ["Insuffisance cardiaque (2019)"], "apci": self.apci}

    def verifier_droits(self, patient_id, lie_apci):
        if self.soap_en_panne:
            raise ConnectionError("SOAP injoignable")
        self.lie_apci.append(lie_apci)
        return self.droits or {"droits_ouverts": True, "taux": 100 if lie_apci else 80,
                               "motif": "APCI" if lie_apci else "taux normal"}

    def declencher_urgence(self, patient_id, type_urgence, motif, simulation):
        if self.rest_en_panne:
            raise ConnectionError("REST injoignable")
        if type_urgence == "CONSULTATION_URGENTE" and not self.creneau_urgent_libre:
            return {"aucun_creneau": True, "details": "Aucun créneau d'urgence dans les 4 heures"}
        self.urgences.append((patient_id, type_urgence))
        self.simulations.append(simulation)
        return {"id": 1, "details": f"{type_urgence} pour {patient_id}"}

    def creer_fiche(self, fiche):
        self.fiches.append(fiche)
        return {"id": len(self.fiches), "statut": "OUVERTE"}

    def fiche_cloturee(self, fiche_id):
        if self.graphql_en_panne:
            raise ConnectionError("GraphQL injoignable")
        return fiche_id in self.cloturees


@pytest.fixture
def services(monkeypatch):
    faux = FauxServices()
    for nom in ("consulter_historique", "verifier_droits", "declencher_urgence", "creer_fiche",
                "fiche_cloturee"):
        monkeypatch.setattr(clients, nom, getattr(faux, nom))
    return faux


@pytest.fixture
def client(services):
    data.reinitialiser()
    return TestClient(app)

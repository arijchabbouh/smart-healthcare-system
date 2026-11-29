"""Les services internes sont simulés par un faux transport httpx et un faux stub gRPC."""
import json
import os
import tempfile

os.environ["JWT_SECRET"] = "secret-des-tests-uniquement-0123456789"  # avant d'importer app
os.environ["SOAP_PASSWORD"] = "mdp-soap-des-tests"
os.environ["BCRYPT_ROUNDS"] = "4"  # bcrypt rapide : jamais en production
os.environ["JOURNAL_FICHIER"] = os.path.join(tempfile.mkdtemp(), "acces.jsonl")

import grpc
import httpx
import pytest
from fastapi.testclient import TestClient

from app import journal, limite, relais, telemetrie
from app.data import UTILISATEURS
from app.generated import telemetrie_pb2 as pb2
from app.main import app
from app.securite import hacher

MOTS_DE_PASSE = {"medecin": "medecin123", "admin": "admin123", "P001": "patient123"}

# Les vrais hachages (12 rounds) sont gardés pour être vérifiés, puis remplacés par des rapides
HACHAGES_PRODUCTION = {nom: compte["hachage"] for nom, compte in UTILISATEURS.items()}
for _nom, _mdp in MOTS_DE_PASSE.items():
    UTILISATEURS[_nom]["hachage"] = hacher(_mdp)

RDV = {1: {"id": 1, "patient_id": "P001", "motif": "URGENCE : test", "urgence": False},
       2: {"id": 2, "patient_id": "P002", "motif": "Contrôle", "urgence": False},
       3: {"id": 3, "patient_id": "P001", "motif": "HYPERTENSION : 195 mmHg", "urgence": True}}


class FauxServices:
    """Répond comme les services ; garde les requêtes reçues pour les vérifier."""

    def __init__(self):
        self.requetes: list[httpx.Request] = []
        self.arretes: set[str] = set()

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        self.requetes.append(requete)
        if requete.url.port in self.arretes:
            raise httpx.ConnectError("connexion refusée")
        chemin = requete.url.path
        if chemin.startswith("/rendez-vous/"):
            return httpx.Response(200, json=RDV[int(chemin.split("/")[-1])])
        if chemin == "/dpi":
            return httpx.Response(200, text="<ok/>", headers={"content-type": "text/xml"})
        return httpx.Response(200, json={"chemin": chemin, "params": dict(requete.url.params)})


class FauxStub:
    def DernieresMesures(self, demande, timeout=None):
        return pb2.ListeMesures(mesures=[pb2.Mesure(patient_id=demande.patient_id, spo2=97,
                                                    horodatage_ms=1_700_000_000_000)])

    def AlertesRecentes(self, demande, timeout=None):
        raise grpc.RpcError()  # simule la télémétrie arrêtée


@pytest.fixture
def services(monkeypatch):
    faux = FauxServices()
    monkeypatch.setattr(relais, "transport", httpx.MockTransport(faux))
    monkeypatch.setattr(telemetrie, "stub", FauxStub())
    monkeypatch.setattr(telemetrie, "est_joignable", lambda delai=0: True)
    return faux


@pytest.fixture
def client(services, tmp_path, monkeypatch):
    limite.reinitialiser()
    monkeypatch.setattr(journal, "FICHIER", tmp_path / "acces.jsonl")  # journal vide à chaque test
    journal.preparer()
    return TestClient(app)


@pytest.fixture
def entetes(client):
    """entetes("medecin") → en-tête Authorization avec un vrai jeton obtenu par /auth/login."""
    def obtenir(nom: str) -> dict:
        r = client.post("/auth/login", json={"username": nom, "password": MOTS_DE_PASSE[nom]})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return obtenir


def corps_json(requete: httpx.Request) -> dict:
    return json.loads(requete.content)

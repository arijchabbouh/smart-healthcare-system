"""Les services internes sont simulés par un faux transport httpx et un faux stub gRPC."""
import json
import os

os.environ["JWT_SECRET"] = "secret-des-tests-uniquement-0123456789"  # avant d'importer app
os.environ["SOAP_PASSWORD"] = "mdp-soap-des-tests"

import grpc
import httpx
import pytest
from fastapi.testclient import TestClient

from app import limite, relais, telemetrie
from app.generated import telemetrie_pb2 as pb2
from app.main import app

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
def client(services):
    limite.reinitialiser()
    return TestClient(app)


_jetons: dict[str, str] = {}  # bcrypt est lent exprès : une seule connexion par compte


@pytest.fixture
def entetes(client):
    """entetes("medecin") → en-tête Authorization avec un vrai jeton obtenu par /auth/login."""
    mots_de_passe = {"medecin": "medecin123", "admin": "admin123", "P001": "patient123"}

    def obtenir(nom: str) -> dict:
        if nom not in _jetons:
            r = client.post("/auth/login", json={"username": nom, "password": mots_de_passe[nom]})
            _jetons[nom] = r.json()["access_token"]
        return {"Authorization": f"Bearer {_jetons[nom]}"}
    return obtenir


def corps_json(requete: httpx.Request) -> dict:
    return json.loads(requete.content)

"""Client de test FastAPI et faux serveur de télémétrie (le vrai est un autre service)."""
import grpc
import pytest
from fastapi.testclient import TestClient

from app import data, telemetrie
from app.generated import telemetrie_pb2 as pb2
from app.main import app


class FausseTelemetrie:
    """Remplace le stub gRPC : répond comme grpc-telemetrie, sans réseau."""

    def DernieresMesures(self, demande, timeout=None):
        mesure = pb2.Mesure(patient_id=demande.patient_id, horodatage_ms=1_700_000_000_000,
                            frequence_cardiaque=165, spo2=95, tension_systolique=130,
                            tension_diastolique=85, temperature=36.84)
        return pb2.ListeMesures(mesures=[mesure])

    def AlertesRecentes(self, demande, timeout=None):
        alerte = pb2.Alerte(id="A00001", patient_id=demande.patient_id, type=pb2.TACHYCARDIE,
                            niveau=pb2.CRITIQUE, valeur=165, message="TACHYCARDIE : 165 bpm",
                            horodatage_ms=1_700_000_000_000)
        return pb2.ListeAlertes(alertes=[alerte])


class TelemetrieArretee:
    def DernieresMesures(self, demande, timeout=None):
        raise grpc.RpcError()

    AlertesRecentes = DernieresMesures


@pytest.fixture
def client(monkeypatch):
    data.reinitialiser()
    monkeypatch.setattr(telemetrie, "stub", FausseTelemetrie())
    return TestClient(app)


@pytest.fixture
def gql(client):
    """Envoie une requête GraphQL et renvoie la réponse JSON."""
    def envoyer(requete: str, variables: dict | None = None) -> dict:
        return client.post("/graphql", json={"query": requete, "variables": variables}).json()
    return envoyer

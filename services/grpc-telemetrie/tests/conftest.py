"""Lance le vrai serveur gRPC sur un port libre et fournit un stub client."""
import grpc
import pytest

from app import data
from app.generated import telemetrie_pb2_grpc as pb2_grpc
from app.server import creer_serveur


@pytest.fixture(scope="session")
def stub():
    serveur, port = creer_serveur("localhost:0")  # port 0 : le système choisit un port libre
    serveur.start()
    canal = grpc.insecure_channel(f"localhost:{port}")
    yield pb2_grpc.TelemetrieStub(canal)
    canal.close()
    serveur.stop(grace=None)


@pytest.fixture(autouse=True)
def donnees_propres():
    data.reinitialiser()

"""Client de test FastAPI : appelle l'API sans lancer de serveur."""
import pytest
from fastapi.testclient import TestClient

from app import data
from app.main import app


@pytest.fixture
def client():
    data.reinitialiser()  # chaque test part des mêmes données
    return TestClient(app)

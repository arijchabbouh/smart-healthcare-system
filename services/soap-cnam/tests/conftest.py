"""Lance le vrai serveur SOAP dans un thread, et crée un client Zeep (comme l'orchestrateur)."""
import os
import threading
from wsgiref.simple_server import WSGIRequestHandler, make_server

os.environ["SOAP_PASSWORD"] = "mdp-soap-des-tests"  # avant d'importer app
os.environ["CNAM_SECRET"] = "secret-cnam-des-tests"

import pytest
from zeep import Client
from zeep.wsse.username import UsernameToken

from app.main import health_app


class _Silencieux(WSGIRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="session")
def url():
    serveur = make_server("127.0.0.1", 0, health_app, handler_class=_Silencieux)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{serveur.server_port}/dpi"
    serveur.shutdown()


@pytest.fixture(scope="session")
def client(url):
    return Client(f"{url}?wsdl", wsse=UsernameToken("orchestrateur", os.environ["SOAP_PASSWORD"]))

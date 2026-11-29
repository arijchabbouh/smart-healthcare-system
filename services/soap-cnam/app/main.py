"""Assemble l'application SOAP et la sert en WSGI.

WSDL disponible sur : http://localhost:8002/dpi?wsdl
"""
import logging
import os

from spyne import Application
from spyne.protocol.soap import Soap11
from spyne.server.wsgi import WsgiApplication

from .securite import verifier_ws_security
from .service import DossierPatientCNAMService
from .types import NS

DossierPatientCNAMService.event_manager.add_listener("method_call", verifier_ws_security)

application = Application(
    [DossierPatientCNAMService],
    name="DossierPatientCNAM",
    tns=NS,
    in_protocol=Soap11(validator="lxml"),  # rejette tout message non conforme au WSDL
    out_protocol=Soap11(),
)
wsgi_app = WsgiApplication(application)


def health_app(environ, start_response):
    """Petite route /health en plus du service SOAP (pour Docker et la gateway)."""
    if environ.get("PATH_INFO") == "/health":
        start_response("200 OK", [("Content-Type", "application/json")])
        return [b'{"status": "ok", "service": "soap-cnam"}']
    return wsgi_app(environ, start_response)


if __name__ == "__main__":
    from waitress import serve

    logging.basicConfig(level=logging.INFO)
    port = int(os.getenv("PORT", "8002"))
    logging.info("Service SOAP CNAM sur http://0.0.0.0:%s/dpi?wsdl", port)
    serve(health_app, host="0.0.0.0", port=port)

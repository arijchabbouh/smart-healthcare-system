"""WS-Security : vérifie le UsernameToken présent dans l'en-tête SOAP."""
import os

from spyne import Fault

from .config import secret_obligatoire

WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
UTILISATEURS = {os.getenv("SOAP_USER", "orchestrateur"): secret_obligatoire("SOAP_PASSWORD")}


def verifier_ws_security(ctx) -> None:
    """Appelé avant chaque opération. Lève une Fault si l'identification est absente ou fausse."""
    for entete in ctx.in_header_doc or []:
        token = entete.find(f".//{{{WSSE}}}UsernameToken")
        if token is not None:
            user = token.findtext(f"{{{WSSE}}}Username")
            mdp = token.findtext(f"{{{WSSE}}}Password")
            if user in UTILISATEURS and UTILISATEURS[user] == mdp:
                return
            break
    raise Fault(faultcode="Client.AuthenticationFailed",
                faultstring="WS-Security : identifiants absents ou invalides")

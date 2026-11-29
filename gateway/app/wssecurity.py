"""Ajoute l'en-tête WS-Security (UsernameToken) à une enveloppe SOAP venant du navigateur.

Le mot de passe SOAP reste donc côté serveur : le navigateur ne le connaît jamais.
"""
import os
import xml.etree.ElementTree as ET

from .config import secret_obligatoire

WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
SOAP_USER = os.getenv("SOAP_USER", "orchestrateur")
SOAP_PASSWORD = secret_obligatoire("SOAP_PASSWORD")

ET.register_namespace("wsse", WSSE)


def ajouter_ws_security(enveloppe: bytes) -> bytes:
    """Lève xml.etree.ElementTree.ParseError si le XML est invalide."""
    racine = ET.fromstring(enveloppe)
    ns_soap = racine.tag[1:].split("}")[0]  # « {http://schemas.xmlsoap.org/soap/envelope/}Envelope »

    entete = racine.find(f"{{{ns_soap}}}Header")
    if entete is None:                       # le Header doit être le premier enfant de l'Envelope
        entete = ET.Element(f"{{{ns_soap}}}Header")
        racine.insert(0, entete)
    for ancien in entete.findall(f"{{{WSSE}}}Security"):
        entete.remove(ancien)                # le client ne choisit pas l'identité utilisée

    securite = ET.SubElement(entete, f"{{{WSSE}}}Security")
    jeton = ET.SubElement(securite, f"{{{WSSE}}}UsernameToken")
    ET.SubElement(jeton, f"{{{WSSE}}}Username").text = SOAP_USER
    ET.SubElement(jeton, f"{{{WSSE}}}Password").text = SOAP_PASSWORD
    return ET.tostring(racine, encoding="utf-8", xml_declaration=True)


def patients_de_l_enveloppe(enveloppe: bytes) -> list[str]:
    """Les identifiantPatient demandés (pour le journal d'accès)."""
    return ["".join(e.itertext()).strip() for e in ET.fromstring(enveloppe).iter()
            if isinstance(e.tag, str) and e.tag.split("}")[-1] == "identifiantPatient"]

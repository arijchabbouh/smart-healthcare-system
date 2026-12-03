"""Clients des services appelés par le workflow : SOAP (Zeep), REST et GraphQL (httpx).

Chaque fonction lève une exception si l'appel échoue : c'est le workflow qui décide quoi faire.
"""
import os
from typing import Optional

import httpx
from zeep import Client
from zeep.transports import Transport
from zeep.wsse.username import UsernameToken

from .config import secret_obligatoire

SOAP_WSDL = os.getenv("SOAP_WSDL", "http://localhost:8002/dpi?wsdl")
SOAP_USER = os.getenv("SOAP_USER", "orchestrateur")
SOAP_PASSWORD = secret_obligatoire("SOAP_PASSWORD")
REST_URL = os.getenv("REST_URL", "http://localhost:8001")
GRAPHQL_URL = os.getenv("GRAPHQL_URL", "http://localhost:8003/graphql")
DELAI = 5  # secondes maximum par appel

_client_soap: Optional[Client] = None


def client_soap() -> Client:
    """Le WSDL n'est téléchargé qu'au premier appel réussi (le service SOAP peut démarrer après nous)."""
    global _client_soap
    if _client_soap is None:
        _client_soap = Client(SOAP_WSDL, wsse=UsernameToken(SOAP_USER, SOAP_PASSWORD),
                              transport=Transport(timeout=DELAI, operation_timeout=DELAI))
    return _client_soap


# ---------- SOAP ----------
def consulter_historique(patient_id: str) -> dict:
    historique = client_soap().service.consulterHistorique(patient_id)
    antecedents = list(historique.antecedents.string) if historique.antecedents else []
    return {"antecedents": antecedents, "apci": historique.apci}


def verifier_droits(patient_id: str, lie_apci: bool) -> dict:
    r = client_soap().service.verifierDroitsCNAM(patient_id, lieAPCI=lie_apci)
    return {"droits_ouverts": bool(r.droitsOuverts), "taux": int(r.tauxPriseEnCharge),
            "motif": r.motif}


# ---------- REST ----------
def declencher_urgence(patient_id: str, type_urgence: str, motif: str, simulation: bool) -> dict:
    r = httpx.post(f"{REST_URL}/urgences", timeout=DELAI,
                   json={"patient_id": patient_id, "type": type_urgence, "motif": motif,
                         "simulation": simulation})
    if r.status_code == 409 and type_urgence == "CONSULTATION_URGENTE":
        return {"aucun_creneau": True, "details": r.json()["detail"]}  # la régulation réoriente
    r.raise_for_status()
    return r.json()


# ---------- GraphQL ----------
MUTATION_FICHE = """
mutation CreerFiche($fiche: FicheUrgenceInput!) {
  creerFicheUrgence(fiche: $fiche) { id statut }
}"""


def _graphql(requete: str, variables: dict, delai: float = DELAI) -> dict:
    r = httpx.post(GRAPHQL_URL, timeout=delai, json={"query": requete, "variables": variables})
    r.raise_for_status()
    corps = r.json()
    if corps.get("errors"):  # GraphQL répond 200 même en cas d'erreur métier
        raise RuntimeError(corps["errors"][0]["message"])
    return corps["data"]


def creer_fiche(fiche: dict) -> dict:
    return _graphql(MUTATION_FICHE, {"fiche": fiche})["creerFicheUrgence"]


def fiche_cloturee(fiche_id: int) -> bool:
    """Délai court : une alerte attend la réponse."""
    fiche = _graphql("query($id: Int!) { ficheUrgence(id: $id) { statut } }", {"id": fiche_id},
                     delai=2)["ficheUrgence"]
    return fiche is not None and fiche["statut"] == "CLOTUREE"

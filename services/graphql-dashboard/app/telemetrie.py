"""Client gRPC : le tableau de bord lit les constantes et les alertes dans grpc-telemetrie."""
import logging
import os

import grpc

from .generated import telemetrie_pb2 as pb2
from .generated import telemetrie_pb2_grpc as pb2_grpc

ADRESSE = os.getenv("TELEMETRIE_ADDR", "localhost:50051")
DELAI = 2  # secondes maximum par appel

# Un seul canal pour toute l'application (gRPC le garde ouvert et le réutilise)
stub = pb2_grpc.TelemetrieStub(grpc.insecure_channel(ADRESSE))


def dernieres_mesures(patient_id: str, limite: int) -> list:
    """Si la télémétrie est arrêtée, on renvoie une liste vide : le reste du dossier reste affichable."""
    try:
        reponse = stub.DernieresMesures(pb2.DemandePatient(patient_id=patient_id, limite=limite),
                                        timeout=DELAI)
        return list(reponse.mesures)
    except grpc.RpcError as erreur:
        logging.warning("Télémétrie indisponible : %s", erreur)
        return []


def alertes_recentes(patient_id: str, limite: int) -> list:
    try:
        reponse = stub.AlertesRecentes(pb2.DemandePatient(patient_id=patient_id, limite=limite),
                                       timeout=DELAI)
        return list(reponse.alertes)
    except grpc.RpcError as erreur:
        logging.warning("Télémétrie indisponible : %s", erreur)
        return []


def nom_type(valeur: int) -> str:
    return pb2.TypeAlerte.Name(valeur)    # 1 → "TACHYCARDIE"


def nom_niveau(valeur: int) -> str:
    return pb2.NiveauAlerte.Name(valeur)  # 3 → "CRITIQUE"

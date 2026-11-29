"""Écoute en continu les alertes CRITIQUES de grpc-telemetrie (server streaming), avec reconnexion."""
import logging
import os
import threading

import grpc

from .generated import telemetrie_pb2 as pb2
from .generated import telemetrie_pb2_grpc as pb2_grpc
from .workflow import executer_workflow

ADRESSE = os.getenv("TELEMETRIE_ADDR", "localhost:50051")
ATTENTE_RECONNEXION = 3  # secondes


def traiter_alerte(alerte: pb2.Alerte) -> None:
    executer_workflow(alerte.patient_id, pb2.TypeAlerte.Name(alerte.type), alerte.valeur,
                      alerte.message, source="CAPTEUR")


def ecouter(arret: threading.Event) -> None:
    """Boucle du thread : s'abonne, traite chaque alerte, et se reconnecte si le flux est coupé."""
    while not arret.is_set():
        try:
            with grpc.insecure_channel(ADRESSE) as canal:
                flux = pb2_grpc.TelemetrieStub(canal).AbonnerAlertes(
                    pb2.FiltreAlertes(niveau_minimum=pb2.CRITIQUE))
                logging.info("Abonné aux alertes CRITIQUES de %s", ADRESSE)
                for alerte in flux:
                    traiter_alerte(alerte)
        except grpc.RpcError as erreur:
            logging.warning("Flux d'alertes coupé (%s), reconnexion dans %d s",
                            erreur.code(), ATTENTE_RECONNEXION)
        arret.wait(ATTENTE_RECONNEXION)


def demarrer() -> threading.Event:
    """Lance l'écoute dans un thread de fond ; renvoie l'événement qui permet de l'arrêter."""
    arret = threading.Event()
    threading.Thread(target=ecouter, args=(arret,), daemon=True, name="ecouteur-alertes").start()
    return arret

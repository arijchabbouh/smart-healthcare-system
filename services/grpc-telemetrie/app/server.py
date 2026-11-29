"""Serveur gRPC de télémétrie : reçoit les mesures, détecte les alertes et les diffuse en direct.

Lancement : python -m app.server   (écoute sur le port 50051)
"""
import itertools
import logging
import os
import queue
import time
from concurrent import futures

import grpc

from . import data, regles
from .diffusion import Diffuseur
from .generated import telemetrie_pb2 as pb2
from .generated import telemetrie_pb2_grpc as pb2_grpc

DELAI_ANTI_REPETITION_MS = 30_000  # même alerte pour le même patient : au plus une fois par 30 s

alertes_en_direct = Diffuseur()
mesures_en_direct = Diffuseur()
_compteur_alertes = itertools.count(1)


def maintenant_ms() -> int:
    return int(time.time() * 1000)


def traiter_mesure(mesure: pb2.Mesure) -> list[pb2.Alerte]:
    """Stocke la mesure, la diffuse aux abonnés, puis lève et diffuse les alertes."""
    if not mesure.horodatage_ms:
        mesure.horodatage_ms = maintenant_ms()
    with data.VERROU:
        data.MESURES[mesure.patient_id].append(mesure)
    mesures_en_direct.publier(mesure)

    levees = []
    for type_, niveau, valeur, message in regles.detecter(mesure):
        cle = (mesure.patient_id, type_, niveau)
        with data.VERROU:
            derniere = data.DERNIERE_ALERTE.get(cle)
            if derniere is not None and mesure.horodatage_ms - derniere < DELAI_ANTI_REPETITION_MS:
                continue  # déjà signalée il y a moins de 30 s
            data.DERNIERE_ALERTE[cle] = mesure.horodatage_ms
            alerte = pb2.Alerte(id=f"A{next(_compteur_alertes):05d}", patient_id=mesure.patient_id,
                                type=type_, niveau=niveau, valeur=valeur, message=message,
                                horodatage_ms=mesure.horodatage_ms)
            data.ALERTES.append(alerte)
        logging.info("Alerte %s %s pour %s : %s", alerte.id, pb2.NiveauAlerte.Name(niveau),
                     alerte.patient_id, message)
        alertes_en_direct.publier(alerte)
        levees.append(alerte)
    return levees


def ecouter(diffuseur: Diffuseur, context, garder):
    """Générateur commun aux deux server streaming : envoie les éléments tant que le client écoute."""
    file = diffuseur.abonner()
    try:
        while context.is_active():
            try:
                element = file.get(timeout=0.5)  # on se réveille régulièrement pour tester is_active()
            except queue.Empty:
                continue
            if garder(element):
                yield element
    finally:
        diffuseur.desabonner(file)


class TelemetrieService(pb2_grpc.TelemetrieServicer):

    def EnvoyerMesures(self, request_iterator, context):
        """Client streaming : on lit les mesures une par une jusqu'à la fin du flux."""
        recues = levees = 0
        for mesure in request_iterator:
            recues += 1
            levees += len(traiter_mesure(mesure))
        return pb2.BilanEnvoi(mesures_recues=recues, alertes_levees=levees)

    def AbonnerAlertes(self, request, context):
        """Server streaming : pousse chaque nouvelle alerte qui passe le filtre."""
        def garder(alerte):
            return (alerte.niveau >= request.niveau_minimum
                    and (not request.patient_id or alerte.patient_id == request.patient_id))
        yield from ecouter(alertes_en_direct, context, garder)

    def SurveillerPatient(self, request, context):
        """Server streaming : les mesures d'un patient, en direct."""
        yield from ecouter(mesures_en_direct, context,
                           lambda mesure: mesure.patient_id == request.patient_id)

    def DernieresMesures(self, request, context):
        limite = request.limite or 10
        with data.VERROU:
            mesures = list(data.MESURES.get(request.patient_id, []))
        return pb2.ListeMesures(mesures=mesures[::-1][:limite])  # la plus récente d'abord

    def AlertesRecentes(self, request, context):
        limite = request.limite or 10
        with data.VERROU:
            alertes = [a for a in data.ALERTES
                       if not request.patient_id or a.patient_id == request.patient_id]
        return pb2.ListeAlertes(alertes=alertes[::-1][:limite])


def creer_serveur(adresse: str) -> tuple[grpc.Server, int]:
    """Crée le serveur (non démarré) et renvoie aussi le port réellement ouvert."""
    serveur = grpc.server(futures.ThreadPoolExecutor(max_workers=20))
    pb2_grpc.add_TelemetrieServicer_to_server(TelemetrieService(), serveur)
    port = serveur.add_insecure_port(adresse)
    return serveur, port


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    serveur, port = creer_serveur(f"[::]:{os.getenv('PORT', '50051')}")
    serveur.start()
    logging.info("Serveur gRPC de télémétrie sur le port %s", port)
    serveur.wait_for_termination()

"""Capteur IoT virtuel : simule les constantes de 5 patients et les envoie en client streaming.

Variables d'environnement :
  TELEMETRIE_ADDR  adresse du serveur gRPC (défaut localhost:50051)
  SCENARIO         crises programmées, ex. « P001=TACHYCARDIE@30,P003=CHUTE@60 »
                   (patient=type@seconde après le démarrage)
  PERIODE          secondes entre deux tours de mesures (défaut 1)
"""
import logging
import os
import random
import time

import grpc

from app.generated import telemetrie_pb2 as pb2
from app.generated import telemetrie_pb2_grpc as pb2_grpc

# Constantes « normales » de chaque patient (aucune ne déclenche d'alerte)
PROFILS = {
    "P001": {"frequence_cardiaque": 82, "spo2": 95, "tension_systolique": 138, "tension_diastolique": 86, "temperature": 36.7},
    "P002": {"frequence_cardiaque": 76, "spo2": 94, "tension_systolique": 125, "tension_diastolique": 80, "temperature": 36.9},
    "P003": {"frequence_cardiaque": 70, "spo2": 96, "tension_systolique": 142, "tension_diastolique": 84, "temperature": 36.5},
    "P004": {"frequence_cardiaque": 88, "spo2": 98, "tension_systolique": 118, "tension_diastolique": 75, "temperature": 36.8},
    "P005": {"frequence_cardiaque": 74, "spo2": 96, "tension_systolique": 120, "tension_diastolique": 78, "temperature": 37.0},
}

# Ce que chaque crise change dans les mesures
CRISES = {
    "TACHYCARDIE": {"frequence_cardiaque": 168},
    "BRADYCARDIE": {"frequence_cardiaque": 36},
    "DETRESSE_RESPIRATOIRE": {"spo2": 83},
    "CHUTE": {"chute_detectee": True},
    "HYPERTENSION": {"tension_systolique": 195},
    "FIEVRE": {"temperature": 40.3},
}
DUREE_CRISE = 10  # secondes


def lire_scenario(texte: str) -> list[tuple[str, str, int]]:
    """« P001=TACHYCARDIE@30 » → [("P001", "TACHYCARDIE", 30)]."""
    scenario = []
    for morceau in filter(None, (m.strip() for m in texte.split(","))):
        patient, reste = morceau.split("=")
        type_crise, seconde = reste.split("@")
        if type_crise not in CRISES:
            raise ValueError(f"Crise inconnue : {type_crise}")
        scenario.append((patient, type_crise, int(seconde)))
    return scenario


def creer_mesure(patient_id: str, crise: str | None) -> pb2.Mesure:
    """Valeurs normales + petit bruit aléatoire, remplacées par celles de la crise éventuelle."""
    p = PROFILS[patient_id]
    valeurs = {
        "frequence_cardiaque": p["frequence_cardiaque"] + random.randint(-3, 3),
        "spo2": p["spo2"] + random.randint(-1, 1),
        "tension_systolique": p["tension_systolique"] + random.randint(-4, 4),
        "tension_diastolique": p["tension_diastolique"] + random.randint(-3, 3),
        "temperature": round(p["temperature"] + random.uniform(-0.2, 0.2), 1),
        "chute_detectee": False,
    }
    if crise:
        valeurs.update(CRISES[crise])
    return pb2.Mesure(patient_id=patient_id, horodatage_ms=int(time.time() * 1000), **valeurs)


def crise_en_cours(patient_id: str, ecoule: float, scenario) -> str | None:
    for patient, type_crise, debut in scenario:
        if patient == patient_id and debut <= ecoule < debut + DUREE_CRISE:
            return type_crise
    return None


def flux_de_mesures(depart: float, scenario, periode: float, tours: int):
    """Générateur : gRPC envoie chaque mesure dès qu'elle est produite (client streaming)."""
    for _ in range(tours):
        ecoule = time.time() - depart
        for patient_id in PROFILS:
            yield creer_mesure(patient_id, crise_en_cours(patient_id, ecoule, scenario))
        time.sleep(periode)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    adresse = os.getenv("TELEMETRIE_ADDR", "localhost:50051")
    scenario = lire_scenario(os.getenv("SCENARIO", ""))
    periode = float(os.getenv("PERIODE", "1"))
    depart = time.time()
    logging.info("Capteur virtuel → %s, scénario : %s", adresse, scenario)

    stub = pb2_grpc.TelemetrieStub(grpc.insecure_channel(adresse))
    while True:
        try:
            # un flux de 10 tours, puis le serveur répond par un bilan, et on recommence
            bilan = stub.EnvoyerMesures(flux_de_mesures(depart, scenario, periode, tours=10))
            logging.info("Bilan : %d mesures envoyées, %d alertes levées",
                         bilan.mesures_recues, bilan.alertes_levees)
        except grpc.RpcError as erreur:
            logging.warning("Serveur injoignable (%s), nouvel essai dans 3 s", erreur.code())
            time.sleep(3)


if __name__ == "__main__":
    main()

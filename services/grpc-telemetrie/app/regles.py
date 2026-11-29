"""Règles de détection des alertes, indépendantes de gRPC (donc faciles à tester)."""
from .generated import telemetrie_pb2 as pb2

# (type, champ de la mesure, sens, seuil ATTENTION, seuil CRITIQUE, unité)
SEUILS = [
    (pb2.TACHYCARDIE, "frequence_cardiaque", "haut", 110, 140, "bpm"),
    (pb2.BRADYCARDIE, "frequence_cardiaque", "bas", 50, 40, "bpm"),
    (pb2.DETRESSE_RESPIRATOIRE, "spo2", "bas", 92, 88, "% SpO2"),
    (pb2.HYPERTENSION, "tension_systolique", "haut", 160, 180, "mmHg"),
    (pb2.FIEVRE, "temperature", "haut", 38.5, 40, "°C"),
]


def depasse(valeur: float, seuil: float, sens: str) -> bool:
    return valeur > seuil if sens == "haut" else valeur < seuil


def detecter(mesure: pb2.Mesure) -> list[tuple[int, int, float, str]]:
    """Renvoie la liste des alertes (type, niveau, valeur, message) déclenchées par une mesure."""
    alertes = []
    for type_, champ, sens, attention, critique, unite in SEUILS:
        valeur = getattr(mesure, champ)
        if depasse(valeur, critique, sens):
            niveau = pb2.CRITIQUE
        elif depasse(valeur, attention, sens):
            niveau = pb2.ATTENTION
        else:
            continue
        alertes.append((type_, niveau, float(valeur),
                        f"{pb2.TypeAlerte.Name(type_)} : {valeur:g} {unite}"))
    if mesure.chute_detectee:
        alertes.append((pb2.CHUTE, pb2.CRITIQUE, 1.0, "CHUTE détectée par l'accéléromètre"))
    return alertes

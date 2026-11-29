"""Pont REST → gRPC : le navigateur ne parle pas gRPC, la gateway traduit en JSON."""
import os
from datetime import datetime, timezone

import grpc
from fastapi import HTTPException

from .generated import telemetrie_pb2 as pb2
from .generated import telemetrie_pb2_grpc as pb2_grpc

ADRESSE = os.getenv("TELEMETRIE_ADDR", "localhost:50051")
DELAI = 2

canal = grpc.insecure_channel(ADRESSE)
stub = pb2_grpc.TelemetrieStub(canal)


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


def mesure_en_json(m: pb2.Mesure) -> dict:
    return {"patient_id": m.patient_id, "horodatage": _iso(m.horodatage_ms),
            "frequence_cardiaque": m.frequence_cardiaque, "spo2": m.spo2,
            "tension_systolique": m.tension_systolique, "tension_diastolique": m.tension_diastolique,
            "temperature": round(m.temperature, 1), "chute_detectee": m.chute_detectee}


def alerte_en_json(a: pb2.Alerte) -> dict:
    return {"id": a.id, "patient_id": a.patient_id, "type": pb2.TypeAlerte.Name(a.type),
            "niveau": pb2.NiveauAlerte.Name(a.niveau), "valeur": round(a.valeur, 2),
            "message": a.message, "horodatage": _iso(a.horodatage_ms)}


def _appeler(methode, demande):
    try:
        return methode(demande, timeout=DELAI)
    except grpc.RpcError:
        raise HTTPException(status_code=503, detail="Service grpc-telemetrie indisponible")


def dernieres_mesures(patient_id: str, limite: int) -> list[dict]:
    r = _appeler(stub.DernieresMesures, pb2.DemandePatient(patient_id=patient_id, limite=limite))
    return [mesure_en_json(m) for m in r.mesures]


def alertes_recentes(patient_id: str, limite: int) -> list[dict]:
    r = _appeler(stub.AlertesRecentes, pb2.DemandePatient(patient_id=patient_id, limite=limite))
    return [alerte_en_json(a) for a in r.alertes]


def est_joignable(delai: float = DELAI) -> bool:
    try:
        grpc.channel_ready_future(canal).result(timeout=delai)
        return True
    except grpc.FutureTimeoutError:
        return False

"""Règles d'accès du rôle PATIENT au portail REST : uniquement ses propres données."""
import json

from fastapi import HTTPException

from . import relais


def refuser(raison: str):
    raise HTTPException(status_code=403, detail=f"Patient : {raison}")


async def verifier_patient(methode: str, chemin: str, params: dict, corps: bytes,
                           patient_id: str) -> dict:
    """Lève 403 si la requête touche les données d'un autre patient. Renvoie les paramètres à utiliser."""
    morceaux = chemin.strip("/").split("/")
    ressource = morceaux[0]

    if ressource in ("creneaux", "medecins"):          # informations publiques, en lecture
        if methode != "GET":
            refuser("lecture seule")
        return params

    if ressource == "patients":                         # /patients/{id}...
        if len(morceaux) < 2 or morceaux[1] != patient_id:
            refuser("accès limité à votre propre dossier")
        return params

    if ressource == "rendez-vous":
        if len(morceaux) == 1 and methode == "GET":     # la liste : filtrée de force sur lui
            return {**params, "patient_id": patient_id}
        if len(morceaux) == 1 and methode == "POST":    # création : pour lui seulement
            try:
                demande = json.loads(corps or b"{}")
            except ValueError:
                demande = {}
            if demande.get("patient_id") != patient_id:
                refuser("rendez-vous pour vous uniquement")
            return params
        # /rendez-vous/{id} : on demande au service à qui appartient ce rendez-vous
        r = await relais.appeler("rest-portail", "GET", f"/rendez-vous/{morceaux[1]}")
        if r.status_code == 200 and r.json()["patient_id"] != patient_id:
            refuser("ce rendez-vous n'est pas le vôtre")
        return params

    refuser(f"accès interdit à /{ressource}")            # urgences, etc.

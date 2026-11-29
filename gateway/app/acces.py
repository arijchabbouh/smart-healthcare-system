"""Règles d'accès au portail REST selon le rôle.

PATIENT : uniquement ses propres données. ADMIN : liste blanche, rien de médical.
La gateway vérifie le chemin exactement tel qu'il sera relayé au service.
"""
import json

from fastapi import HTTPException

from . import relais


# Liste blanche : l'admin gère les médecins et voit les créneaux, rien de médical
ROUTES_ADMIN = {
    "medecins": {"GET", "POST", "PUT", "DELETE"},
    "creneaux": {"GET"},
}


def normaliser(chemin: str) -> str:
    """Refuse « . » et « .. » (sinon patients/P001/../P002 contourne le contrôle)."""
    segments = [s for s in chemin.split("/") if s]  # les segments vides sont ignorés
    # « % » restant = double encodage (%252e) ; ? et # changeraient le chemin relayé
    if any(s in {".", ".."} or any(c in s for c in "%\\?#") for s in segments):
        raise HTTPException(status_code=400, detail="Chemin invalide")
    return "/".join(segments)


def verifier_role(methode: str, chemin: str, role: str) -> None:
    """Lève 403 si le rôle n'a pas le droit d'appeler cette ressource."""
    ressource = chemin.split("/")[0]
    if role == "ADMIN":
        if methode not in ROUTES_ADMIN.get(ressource, set()):
            raise HTTPException(status_code=403,
                                detail="L'administrateur n'accède pas à cette ressource")
    elif ressource == "medecins" and methode != "GET":
        raise HTTPException(status_code=403, detail="Seul l'administrateur gère les médecins")


def refuser(raison: str):
    raise HTTPException(status_code=403, detail=f"Patient : {raison}")


async def verifier_patient(methode: str, chemin: str, params: dict, corps: bytes,
                           patient_id: str, noter=lambda id_: None) -> dict:
    """Lève 403 si la requête touche les données d'un autre patient. Renvoie les paramètres à utiliser.

    noter(id) signale au journal d'accès le patient visé, même si l'accès est refusé.
    """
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
            noter(demande.get("patient_id"))
            if demande.get("patient_id") != patient_id:
                refuser("rendez-vous pour vous uniquement")
            return params
        # /rendez-vous/{id} : on demande au service à qui appartient ce rendez-vous
        r = await relais.appeler("rest-portail", "GET", f"/rendez-vous/{morceaux[1]}")
        if r.status_code == 200:
            rdv = r.json()
            noter(rdv["patient_id"])
            if rdv["patient_id"] != patient_id:
                refuser("ce rendez-vous n'est pas le vôtre")
            # ni annuler, ni déplacer (déplacer libérerait aussi le créneau d'urgence)
            if methode != "GET" and rdv["urgence"]:
                refuser("un rendez-vous d'urgence ne peut être annulé ou déplacé que par un médecin")
        return params

    refuser(f"accès interdit à /{ressource}")            # urgences, etc.

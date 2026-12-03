"""Journal d'accès aux données de santé (loi 2004-63, art. 19 : savoir qui a accédé, à quoi et quand).

Fichier JSON Lines en ajout seul : aucune route ne le modifie ni ne l'efface.
On n'y écrit jamais de corps de requête, de paramètres, de jeton ni de mot de passe.
"""
import json
import logging
import os
import re
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import Request

FICHIER = Path(os.getenv("JOURNAL_FICHIER", "journal/acces.jsonl"))
TAILLE_MAX = 5 * 1024 * 1024  # au-delà, le fichier est archivé et un nouveau commence
RESSOURCES = {"rest", "soap", "graphql", "telemetrie", "orchestrateur"}
REST_PUBLIQUES = {"medecins", "creneaux"}  # pas des données de santé
ID_PATIENT = re.compile(r"P\d{3}")

_verrou = threading.Lock()


def preparer() -> None:
    """Au démarrage : échoue tout de suite si le journal n'est pas inscriptible."""
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    FICHIER.open("a").close()


def segments(chemin: str) -> list[str]:
    return [s for s in chemin.split("/") if s]  # comme acces.normaliser : « // » ne contourne rien


def concerne(chemin: str) -> bool:
    """Tout /api/<ressource> est journalisé, sauf les médecins et les créneaux. Le journal aussi."""
    s = segments(chemin)
    if s[:3] == ["api", "admin", "journal"]:
        return True
    if len(s) < 2 or s[0] != "api" or s[1] not in RESSOURCES:
        return False
    publique = s[1] == "rest" and len(s) > 2 and s[2] in REST_PUBLIQUES and ".." not in s
    return not publique


# ---------- Patients concernés ----------
def noter_patients(request: Request, *ids: Any) -> None:
    """Ajoute des patients à la ligne de journal de cette requête (tout autre texte est ignoré)."""
    for id_ in ids:
        if isinstance(id_, str) and ID_PATIENT.fullmatch(id_):
            request.state.patients.add(id_)


def noter_patients_dans(request: Request, contenu: Any) -> None:
    """Relève les patient_id d'un objet ou d'une liste d'objets renvoyés par un service."""
    for element in contenu if isinstance(contenu, list) else [contenu]:
        if isinstance(element, dict):
            noter_patients(request, element.get("patient_id"))


def noter_patient_du_chemin(request: Request) -> None:
    s = segments(request.scope["path"])
    if ".." in s:
        return
    if s[:3] == ["api", "rest", "patients"]:
        noter_patients(request, *s[3:4])
    elif s[:2] == ["api", "telemetrie"]:
        noter_patients(request, *s[2:3])


# ---------- Écriture, rotation et lecture ----------
def archives() -> list[Path]:
    """Les fichiers archivés, du plus ancien au plus récent (acces-20261129.jsonl, puis …-2.jsonl)."""
    motif = re.compile(re.escape(FICHIER.stem) + r"-(\d{8})(?:-(\d+))?" + re.escape(FICHIER.suffix))
    trouvees = []
    for f in FICHIER.parent.iterdir():
        m = motif.fullmatch(f.name)
        if m:
            trouvees.append((m[1], int(m[2] or 1), f))
    return [f for _, _, f in sorted(trouvees)]


def _archiver() -> None:
    """Renomme le fichier trop gros. Une archive existante n'est jamais écrasée."""
    base = f"{FICHIER.stem}-{datetime.now(timezone.utc):%Y%m%d}"
    numero, cible = 1, FICHIER.with_name(base + FICHIER.suffix)
    while cible.exists():
        numero += 1
        cible = FICHIER.with_name(f"{base}-{numero}{FICHIER.suffix}")
    try:
        FICHIER.rename(cible)
    except OSError:  # on continue dans le même fichier, nouvel essai à la prochaine ligne
        logging.exception("Archivage du journal impossible")


def ecrire(request: Request, code: int) -> None:
    utilisateur = getattr(request.state, "utilisateur", None) or {}
    noter_patient_du_chemin(request)
    ligne = {"date": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
             "identifiant": utilisateur.get("sub"), "role": utilisateur.get("role"),
             "methode": request.method, "chemin": request.scope["path"][:200],
             "patients": sorted(request.state.patients), "code": code,
             "request_id": request.state.request_id}
    texte = json.dumps(ligne, ensure_ascii=True) + "\n"  # les retours à la ligne sont échappés
    with _verrou:
        if FICHIER.exists() and FICHIER.stat().st_size >= TAILLE_MAX:
            _archiver()
        with FICHIER.open("a", encoding="utf-8") as f:
            f.write(texte)


def lire(patient_id: Optional[str], identifiant: Optional[str], limite: int) -> list[dict]:
    """Les dernières lignes qui correspondent (archives comprises), de la plus récente à la plus ancienne."""
    with _verrou:  # pas de rotation entre la liste et l'ouverture des fichiers
        courant = [FICHIER] if FICHIER.exists() else []  # absent juste après une rotation ratée
        fichiers = [f.open(encoding="utf-8") for f in (archives() + courant)[::-1]]
    resultat: list[dict] = []
    for f in fichiers:
        with f:
            if len(resultat) < limite:
                trouvees = deque(_filtrer(f, patient_id, identifiant), maxlen=limite - len(resultat))
                resultat += list(trouvees)[::-1]
    return resultat


def _filtrer(textes, patient_id: Optional[str], identifiant: Optional[str]):
    for texte in textes:
        try:
            ligne = json.loads(texte)
        except ValueError:  # ligne coupée par un arrêt brutal
            continue
        if patient_id and patient_id not in ligne["patients"]:
            continue
        if identifiant and ligne["identifiant"] != identifiant:
            continue
        yield ligne

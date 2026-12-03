"""API Gateway : point d'entrée unique, authentification JWT, rôles, relais vers les 4 services."""
import asyncio
import logging
import re
import uuid
import xml.etree.ElementTree as ET

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import acces, journal, limite, relais, telemetrie
from .securite import (administrateur, authentifier, creer_jeton, personnel_soignant,
                       utilisateur_courant)
from .wssecurity import ajouter_ws_security, patients_de_l_enveloppe

app = FastAPI(title="API Gateway Smart Healthcare", version="1.0.0",
              description="Point d'entrée unique : JWT, contrôle d'accès par rôle, "
                          "relais REST / SOAP / GraphQL et pont REST → gRPC.")


journal.preparer()
FORMAT_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


@app.middleware("http")
async def identifiant_et_journal(request: Request, call_next):
    """Donne un X-Request-ID à chaque requête, et journalise les accès aux données de santé."""
    recu = request.headers.get("X-Request-ID", "")
    # écrit dans le journal : on n'accepte du client qu'un identifiant court et simple
    request.state.request_id = recu if FORMAT_REQUEST_ID.fullmatch(recu) else uuid.uuid4().hex[:12]
    request.state.patients = set()
    code = 500  # si call_next lève une exception
    try:
        reponse = await call_next(request)
        code = reponse.status_code
    finally:
        if journal.concerne(request.scope["path"]):
            try:
                await run_in_threadpool(journal.ecrire, request, code)
            except OSError:  # pas de trace écrite : on ne rend pas les données
                logging.exception("Journal d'accès indisponible")
                reponse = JSONResponse({"detail": "Journal d'accès indisponible"}, status_code=503)
    reponse.headers["X-Request-ID"] = request.state.request_id
    return reponse


# ---------- Authentification ----------
class Identifiants(BaseModel):
    username: str = Field(max_length=64)
    password: str


class Jeton(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    patient_id: str | None = None


@app.post("/auth/login", response_model=Jeton, tags=["Authentification"],
          responses={401: {"description": "Identifiants incorrects"},
                     429: {"description": "Trop d'échecs : réessayer plus tard (Retry-After)"}})
def login(identifiants: Identifiants):
    attente = limite.commencer(identifiants.username)
    if attente:
        raise HTTPException(status_code=429, detail="Trop d'échecs de connexion, réessayez plus tard",
                            headers={"Retry-After": str(attente)})
    compte = authentifier(identifiants.username, identifiants.password)
    if compte is None:
        raise HTTPException(status_code=401, detail="Identifiants incorrects")
    limite.reussir(identifiants.username)
    return Jeton(access_token=creer_jeton(identifiants.username, compte), role=compte["role"],
                 username=identifiants.username, patient_id=compte["patient_id"])


@app.get("/auth/moi", tags=["Authentification"])
def moi(utilisateur: dict = Depends(utilisateur_courant)):
    """Contenu du jeton (utile au client web pour afficher le rôle)."""
    return utilisateur


# ---------- Supervision ----------
DELAI_SANTE = 1.5  # secondes : le healthcheck Docker de la gateway coupe à 3 s


async def _etat_http(service: str) -> str:
    try:
        r = await relais.appeler(service, "GET", "/health", delai=DELAI_SANTE)
        return "ok" if r.status_code == 200 else "erreur"
    except HTTPException:
        return "indisponible"


@app.get("/health", tags=["Supervision"])
async def health():
    """État de la gateway et de chaque service (vérifiés en parallèle pour rester rapide)."""
    noms = list(relais.SERVICES)
    *etats, grpc_ok = await asyncio.gather(*(_etat_http(n) for n in noms),
                                           run_in_threadpool(telemetrie.est_joignable, DELAI_SANTE))
    services = dict(zip(noms, etats)) | {"grpc-telemetrie": "ok" if grpc_ok else "indisponible"}
    return {"status": "ok", "service": "gateway", "services": services}


# ---------- Administration : statistiques sans données nominatives ----------
async def _lire_liste(service: str, chemin: str) -> list | None:
    """La liste renvoyée par un service, ou None s'il est arrêté ou en erreur."""
    try:
        r = await relais.appeler(service, "GET", chemin, delai=3)
        contenu = r.json() if r.status_code == 200 else None
    except (HTTPException, ValueError):
        return None
    return contenu if isinstance(contenu, list) else None


@app.get("/api/admin/statistiques", tags=["Administration"],
         dependencies=[Depends(administrateur)])
async def statistiques_admin() -> dict[str, int | None]:
    """La gateway agrège elle-même : l'admin ne reçoit que des nombres (null = service arrêté).

    Les simulations ne sont pas comptées.
    """
    medecins, creneaux, rdvs, workflows = await asyncio.gather(
        _lire_liste("rest-portail", "/medecins"), _lire_liste("rest-portail", "/creneaux"),
        _lire_liste("rest-portail", "/rendez-vous"), _lire_liste("orchestrateur", "/workflows"))

    def nombre(elements: list | None) -> int | None:
        return None if elements is None else len(elements)

    confirmes = None if rdvs is None else [r for r in rdvs if r.get("statut") == "CONFIRME"]
    reels = None if workflows is None else [w for w in workflows if w.get("source") != "SIMULATION"]
    return {"medecins": nombre(medecins), "creneaux_libres": nombre(creneaux),
            "rendez_vous_confirmes": nombre(confirmes), "workflows_urgence": nombre(reels)}


class LigneJournal(BaseModel):
    date: str
    identifiant: str | None   # null : sans jeton valide
    role: str | None
    methode: str
    chemin: str
    patients: list[str]
    code: int
    request_id: str


@app.get("/api/admin/journal", tags=["Administration"], response_model=list[LigneJournal],
         dependencies=[Depends(administrateur)])
def journal_acces(request: Request, patient_id: str | None = None, identifiant: str | None = None,
                  limite: int = Query(100, ge=1, le=500)):
    """Qui a accédé à quoi et quand, jamais le contenu médical. Lecture seule, plus récent d'abord.

    Cette consultation est elle-même journalisée.
    """
    journal.noter_patients(request, patient_id)
    return journal.lire(patient_id, identifiant, limite)


# ---------- REST : patients, médecins, admin ----------
async def api_rest(chemin: str, request: Request, utilisateur: dict = Depends(utilisateur_courant)):
    chemin = acces.normaliser(chemin)  # on vérifie exactement ce qui sera relayé
    acces.verifier_role(request.method, chemin, utilisateur["role"])
    params, corps = dict(request.query_params), await request.body()
    if utilisateur["role"] == "PATIENT":
        params = await acces.verifier_patient(request.method, chemin, params, corps,
                                              utilisateur["patient_id"],
                                              noter=lambda id_: journal.noter_patients(request, id_))
    journal.noter_patients(request, params.get("patient_id"))
    return await relais.relayer("rest-portail", request.method, f"/{chemin}", request,
                                params=params, corps=corps)


# une route par méthode HTTP : chacune a ainsi son propre identifiant dans l'OpenAPI
for _methode in ("GET", "POST", "PUT", "DELETE"):
    app.add_api_route("/api/rest/{chemin:path}", api_rest, methods=[_methode], tags=["REST"],
                      name=f"rest_{_methode.lower()}")


# ---------- SOAP : la gateway ajoute WS-Security ----------
@app.get("/api/soap", tags=["SOAP"], dependencies=[Depends(personnel_soignant)])
async def api_soap_wsdl(request: Request):
    """GET /api/soap?wsdl renvoie le contrat WSDL."""
    return await relais.relayer("soap-cnam", "GET", "/dpi", request, params=dict(request.query_params))


@app.post("/api/soap", tags=["SOAP"], dependencies=[Depends(personnel_soignant)])
async def api_soap(request: Request):
    try:
        enveloppe = ajouter_ws_security(await request.body())
    except ET.ParseError:
        raise HTTPException(status_code=400, detail="Enveloppe SOAP (XML) invalide")
    journal.noter_patients(request, *patients_de_l_enveloppe(enveloppe))
    return await relais.relayer("soap-cnam", "POST", "/dpi", request, corps=enveloppe,
                                content_type="text/xml; charset=utf-8")


# ---------- GraphQL et orchestrateur ----------
@app.post("/api/graphql", tags=["GraphQL"], dependencies=[Depends(personnel_soignant)])
async def api_graphql(request: Request):
    return await relais.relayer("graphql-dashboard", "POST", "/graphql", request,
                                corps=await request.body())


async def api_orchestrateur(chemin: str, request: Request):
    chemin = acces.normaliser(chemin)
    return await relais.relayer("orchestrateur", request.method, f"/{chemin}", request,
                                params=dict(request.query_params), corps=await request.body())


for _methode in ("GET", "POST"):
    app.add_api_route("/api/orchestrateur/{chemin:path}", api_orchestrateur, methods=[_methode],
                      tags=["Orchestrateur"], name=f"orchestrateur_{_methode.lower()}",
                      dependencies=[Depends(personnel_soignant)])


# ---------- Pont REST → gRPC (fonctions « def » : FastAPI les exécute dans un thread) ----------
@app.get("/api/telemetrie/alertes", tags=["Télémétrie (gRPC)"],
         dependencies=[Depends(personnel_soignant)])
def api_alertes_toutes(request: Request, limite: int = 20):
    alertes = telemetrie.alertes_recentes("", limite)
    journal.noter_patients_dans(request, alertes)
    return alertes


@app.get("/api/telemetrie/{patient_id}/mesures", tags=["Télémétrie (gRPC)"],
         dependencies=[Depends(personnel_soignant)])
def api_mesures(patient_id: str, limite: int = 10):
    return telemetrie.dernieres_mesures(patient_id, limite)


@app.get("/api/telemetrie/{patient_id}/alertes", tags=["Télémétrie (gRPC)"],
         dependencies=[Depends(personnel_soignant)])
def api_alertes(patient_id: str, limite: int = 10):
    return telemetrie.alertes_recentes(patient_id, limite)

"""Relais HTTP vers les services internes (reverse proxy)."""
import os
from typing import Optional

import httpx
from fastapi import HTTPException, Request, Response

from . import journal

SERVICES = {
    "rest-portail": os.getenv("REST_URL", "http://localhost:8001"),
    "soap-cnam": os.getenv("SOAP_URL", "http://localhost:8002"),
    "graphql-dashboard": os.getenv("GRAPHQL_URL", "http://localhost:8003"),
    "orchestrateur": os.getenv("ORCHESTRATEUR_URL", "http://localhost:8004"),
}
DELAI = 10  # secondes

transport: Optional[httpx.AsyncBaseTransport] = None  # remplacé par un faux transport dans les tests


async def appeler(service: str, methode: str, chemin: str, request: Optional[Request] = None,
                  params: Optional[dict] = None, corps: bytes = b"",
                  content_type: Optional[str] = None, delai: float = DELAI) -> httpx.Response:
    """Envoie la requête au service ; 503 s'il est arrêté ou ne répond pas."""
    entetes = {}
    if request is not None:
        entetes["X-Request-ID"] = request.state.request_id  # même identifiant de bout en bout
        content_type = content_type or request.headers.get("content-type")
    if content_type:
        entetes["Content-Type"] = content_type
    try:
        async with httpx.AsyncClient(transport=transport, timeout=delai) as client:
            return await client.request(methode, f"{SERVICES[service]}{chemin}", params=params,
                                        content=corps, headers=entetes)
    except httpx.TransportError:  # connexion refusée, délai dépassé…
        raise HTTPException(status_code=503, detail=f"Service {service} indisponible")


async def relayer(service: str, methode: str, chemin: str, request: Request, **options) -> Response:
    """Appelle le service et renvoie sa réponse telle quelle au client."""
    r = await appeler(service, methode, chemin, request, **options)
    # patients concernés, pour le journal d'accès (l'en-tête interne n'est pas renvoyé au client)
    journal.noter_patients(request, *r.headers.get("X-Patients-Consultes", "").split(","))
    if "json" in r.headers.get("content-type", "") and service != "graphql-dashboard":
        try:
            journal.noter_patients_dans(request, r.json())
        except ValueError:
            pass
    return Response(content=r.content, status_code=r.status_code,
                    media_type=r.headers.get("content-type"))

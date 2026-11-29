"""Point d'entrée du service GraphQL : Tableau de bord médical.

GraphiQL (interface de test) : http://localhost:8003/graphql
"""
from fastapi import FastAPI, Request
from strawberry.fastapi import GraphQLRouter

from . import data
from .schema import schema

app = FastAPI(title="Tableau de bord médical (GraphQL)", version="1.0.0")
app.include_router(GraphQLRouter(schema), prefix="/graphql")


@app.middleware("http")
async def patients_consultes(request: Request, call_next):
    """Indique à la gateway, pour son journal, les patients réellement lus (listes comprises)."""
    consultes: set[str] = set()
    data.CONSULTES.set(consultes)
    reponse = await call_next(request)
    if consultes:
        reponse.headers["X-Patients-Consultes"] = ",".join(sorted(consultes))
    return reponse


@app.get("/health", tags=["Supervision"])
def health():
    return {"status": "ok", "service": "graphql-dashboard"}

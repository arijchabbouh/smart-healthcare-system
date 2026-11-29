"""Point d'entrée du service GraphQL : Tableau de bord médical.

GraphiQL (interface de test) : http://localhost:8003/graphql
"""
from fastapi import FastAPI
from strawberry.fastapi import GraphQLRouter

from .schema import schema

app = FastAPI(title="Tableau de bord médical (GraphQL)", version="1.0.0")
app.include_router(GraphQLRouter(schema), prefix="/graphql")


@app.get("/health", tags=["Supervision"])
def health():
    return {"status": "ok", "service": "graphql-dashboard"}

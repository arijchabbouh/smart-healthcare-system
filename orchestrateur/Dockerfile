# Orchestrateur (FastAPI) : client gRPC, SOAP, REST et GraphQL. Contexte de build : racine du projet.
FROM python:3.10-slim
WORKDIR /app

COPY orchestrateur/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto ./proto
COPY scripts ./scripts
COPY orchestrateur/app ./app
RUN python scripts/generer_grpc.py app/generated

RUN useradd --create-home appuser
USER appuser

EXPOSE 8004
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8004"]

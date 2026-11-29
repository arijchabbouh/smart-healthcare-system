# Service GraphQL (Strawberry + FastAPI), client gRPC de la télémétrie. Contexte : racine du projet.
FROM python:3.10-slim
WORKDIR /app

COPY services/graphql-dashboard/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto ./proto
COPY scripts ./scripts
COPY services/graphql-dashboard/app ./app
RUN python scripts/generer_grpc.py app/generated

RUN useradd --create-home appuser
USER appuser

EXPOSE 8003
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003"]

# API Gateway (FastAPI) : JWT, rôles, relais HTTP et pont REST → gRPC. Contexte : racine du projet.
FROM python:3.10-slim
WORKDIR /app

COPY gateway/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto ./proto
COPY scripts ./scripts
COPY gateway/app ./app
RUN python scripts/generer_grpc.py app/generated

RUN useradd --create-home appuser && mkdir /journal && chown appuser /journal && chmod 700 /journal
USER appuser

EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
